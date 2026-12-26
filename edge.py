#!/usr/bin/env python3
"""Tek kökenli (single-origin) kenar katmanı — yol önekini porta çevirir.

Neden var: üç yüzey üç ayrı süreçte, üç ayrı portta çalışıyor ve bu ayrım
bilinçli (puan durumu patlarsa kayıt düşmemeli; her süreç kendi yeniden
başlatma politikasına sahip). Cloudflare ise bize tek bir hostname veriyor.
Bu dosya o ikisini bağlar: tek bir yol öneki tablosu, başka hiçbir şey.

    /f1/        -> 8103  hafta sonu (seans kartları)
    /f1/canli/  -> 8099  canlı timing
    /f1/arsiv/  -> 8100  arşiv (salt okunur + sohbet)
    /f1/puan/   -> 8101  puan durumu

Bu bir yol yeniden yazıcıdır, ters vekil değil: durum, önbellek, kimlik
bilgisi tutmaz. Ölürse portlar çalışmaya devam eder; systemd beş saniyede
geri getirir. Süreçlerin hiçbiri bu dosyanın varlığını bilmez.

Neden süreçleri birleştirmiyoruz: birleşik süreçte arşivin CPU'ya binen
grafik hesabı ya da puan durumunun 15 sn'lik HTTP zaman aşımı, feed'i okuyan
döngüyle aynı event loop'u paylaşırdı. Ayrı süreçlerde bu imkânsız.
"""
from __future__ import annotations

import http.client
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.environ.get("F1_EDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("F1_EDGE_PORT", "8102"))

#: Yol öneki -> (hedef port, sonundaki eğik çizgi olmadan önek).
#: Sıra önemli: en uzun önek önce denenir.
ROUTES: tuple[tuple[str, str, int], ...] = (
    ("/f1/arsiv", "Arşiv", 8100),
    ("/f1/puan", "Puan Durumu", 8101),
    ("/f1/canli", "Canlı", 8099),
    # The welcome grid takes the bare prefix: it is the page worth landing on
    # (it answers "what is on, which session am I in"), and the timing table is
    # one click away at /f1/canli/. Port access is untouched -- 8099 still serves
    # the live table directly, because a hand-typed bookmark must not break.
    ("/f1", "Hafta Sonu", 8103),
)

#: Atlanacak hop-by-hop başlıklar. Bunlar tek bir bağlantıya ait; vekilden
#: geçerlerse istemci ile hedef sunucu arasında yanlış bir söz verirler
#: (özellikle Connection/Transfer-Encoding: gövde kodlaması bizim işimiz).
_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
}

#: Hedefe bağlanma zaman aşımı (saniye).
#:
#: 30 sn'ydi ve YANLIŞTI: LLM cevabı 70-110 sn sürebiliyor (THINK_TIMEOUT=300
#: analysis.py'de). Sohbet isteği sürerken kenar katmanı bağlantıyı kesiyor,
#: 502 üretiyor ve Cloudflare istemciye HTML hata sayfası döndürüyordu -- yani
#: kullanıcı "Unexpected token '<' ... is not valid JSON" görüyordu. Vekilin
#: işi hedefin kendi zaman aşımına karışmak değil, ona yetecek kadar beklemektir.
#:
#: Basamaklı bütçe: hedefin kendi sınırı 300 sn, kenar 360 sn, Cloudflare 100
#: sn'de SADECE baytsız bağlantıyı keser (düşünen model bayt göndermiyor ama
#: bağlantı canlı; istek gövdesi gitti, yanıt bekleniyor). Kenarın üstte olması
#: doğru sıra: alttaki sınırı üstteki keserse hata mesajı kaybolur.
UPSTREAM_TIMEOUT = float(os.environ.get("F1_EDGE_UPSTREAM_TIMEOUT", "360"))

#: SSE akışında tek bir okuma için bekleme. Akış kendi kendine ping atıyor
#: (sunucu tarafı SSE_PING_SECS=20), yani 90 sn sessizlik gerçekten kopmuş bir
#: bağlantı demektir. Bu sınır istek zaman aşımı DEĞİL; yalnız akışı ayakta
#: tutan okumayı bekler.
STREAM_READ_TIMEOUT = float(os.environ.get("F1_EDGE_STREAM_TIMEOUT", "90"))


def match(path: str) -> tuple[str, str, int] | None:
    """Yolu bir rotaya eşler. Dönen: (önek, ad, port)."""
    for prefix, name, port in ROUTES:
        if path == prefix or path.startswith(prefix + "/"):
            return prefix, name, port
    return None


class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1: Cloudflare tek bağlantıda çok istek yapar; 1.0'da her istek
    # yeni TCP demek olurdu.
    protocol_version = "HTTP/1.1"
    server_version = "f1-edge"
    sys_version = ""

    # ---- küçük yanıtlar (bizim ürettiğimiz) ----
    def _send_text(self, code: int, text: str, extra: dict | None = None) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # ---- 1. yönlendirme: önek eğik çizgisiz gelirse ----
    # Göreli adresler (api/..., static/...) sayfanın kendi dizinine göre
    # çözülür. `/f1/arsiv` ile `/f1/arsiv/` arasındaki tek fark budur; ilkinde
    # tarayıcı tabanı `/f1/` sanıp `api/races` isteğini `/f1/api/races` yapar
    # ve 404 alır. Bu yüzden eğik çizgiyi biz ekliyoruz, tarayıcıya bırakmıyoruz.
    def _redirect_with_slash(self, prefix: str, suffix: str = "") -> None:
        """`suffix` sorgu dizesidir ("" ya da "?a=1"); kaybolmamalı."""
        target = prefix + "/" + suffix
        self._send_text(301, "yönlendirildi: " + target, {"Location": target})

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        self._proxy("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._proxy("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._proxy("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._proxy("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._proxy("OPTIONS")

    # ---- 2. asıl iş ----
    def _proxy(self, method: str) -> None:
        # Sorgu dizesi eşleşmeye GİRMEZ. Girerse `/f1/arsiv?rid=7` hiçbir
        # öneğe tam oturmaz, `/f1` öneğine düşer ve arşiv isteği sessizce
        # canlı yüzeye gider -- 404 bile değil, yanlış cevap. Yolu ayırıyoruz,
        # dizeyi sonra geri ekliyoruz.
        path, sep, query = self.path.partition("?")
        m = match(path)
        if m is None:
            port = self.server.server_address[1]
            self._send_text(
                404,
                "F1 kenar katmanı (port %d)\n\n"
                "Yollar:\n"
                "  /f1/        hafta sonu (port 8103)\n"
                "  /f1/canli/  canlı timing (port 8099)\n"
                "  /f1/arsiv/  arşiv (port 8100)\n"
                "  /f1/puan/   puan durumu (port 8101)\n" % port,
            )
            return
        prefix, _name, port = m

        # `/f1/arsiv` ya da `/f1/arsiv?x=1`: önce eğik çizgiyi ekle, sorguyu koru.
        if path == prefix:
            self._redirect_with_slash(prefix, sep + query)
            return

        rest = path[len(prefix):] + sep + query   # `/` ya da `/api/races?...`
        assert rest.startswith("/")

        # Gövde: yalnız Content-Length varsa vardır. Yüzeylerde chunked yükleme
        # yok (hepsi küçük JSON POST'ları), o yüzden bunu desteklememek bilinçli.
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None

        fwd = {k: v for k, v in self.headers.items() if k.lower() not in _HOP}
        fwd["Host"] = "127.0.0.1:%d" % port
        # Şema bilgisi hedefe taşınır: Cloudflare'de TLS kenarda biter, hedef
        # süreç http görür. Şu an bunu okuyan yok; log/kurunun yanlış bilgi
        # göstermemesi için geçiriyoruz.
        fwd["X-Forwarded-Proto"] = self.headers.get("X-Forwarded-Proto", "https")
        fwd["X-Forwarded-Host"] = self.headers.get("Host", "")
        if body is None:
            fwd.pop("Content-Length", None)

        upstream = http.client.HTTPConnection("127.0.0.1", port, timeout=UPSTREAM_TIMEOUT)
        try:
            upstream.putrequest(method, rest, skip_host=True,
                                skip_accept_encoding=True)
            for k, v in fwd.items():
                upstream.putheader(k, v)
            if body is not None:
                upstream.putheader("Content-Length", str(len(body)))
            upstream.endheaders()
            if body is not None:
                upstream.send(body)

            resp = upstream.getresponse()
            self._relay(resp, prefix)
        except (BrokenPipeError, ConnectionResetError):
            # İstemci gitti. SSE'de bu normal: sekme kapanır. Sessiz geç.
            pass
        except Exception as exc:  # noqa: BLE001
            # Hedef süreç kapalıysa ya da zaman aşımına düştüyse buraya geliriz.
            # Üst katmana 502: "kenar ayakta, arkası yok" — sessiz boş sayfa
            # göstermekten iyidir.
            #
            # Sebebi journal'a YAZ: ilk sürümde yalnız istemciye yazıyordu ve
            # 502'lerin neden çıktığını logdan anlayamadık, kod okuyarak
            # bulmak zorunda kaldık. Tek satır, istisna türü ve metniyle.
            sys.stderr.write("502 %s %s -> :%d (%s: %s)\n"
                             % (self.command, rest, port,
                                type(exc).__name__, exc))
            if not self.wfile.closed:
                try:
                    self._send_text(502, "kenar katmanı: %d portuna ulaşılamadı (%s)\n"
                                         % (port, exc))
                except Exception:  # noqa: BLE001
                    pass
        finally:
            upstream.close()

    def _relay(self, resp: http.client.HTTPResponse, prefix: str) -> None:
        ctype = resp.getheader("Content-Type", "") or ""
        streaming = ctype.startswith("text/event-stream")

        # send_response() kendi Server ve Date başlıklarımızı, aşağıda
        # kopyaladığımız üst katman başlıklarından ÖNCE ekler: her yanıt iki
        # tane taşıyordu. send_response_only() hiçbir şey eklemez; doğru olan
        # üst katmanın başlıkları.
        self.send_response_only(resp.status, resp.reason)
        if not resp.getheader("Date"):
            self.send_header("Date", self.date_time_string())
        for k, v in resp.getheaders():
            if k.lower() in _HOP:
                continue
            if k.lower() == "location" and v.startswith("/"):
                # Üst katmanın `/api/x` gibi mutlak bir yönlendirmesi öneğin
                # dışına düşerdi; öneği geri koyunca yüzeye dönüyor.
                if not v.startswith(prefix + "/") and v != prefix:
                    v = prefix + v
            self.send_header(k, v)

        if streaming:
            # SSE: uzunluk bilinemez, akış istemciye kapanana kadar sürer.
            # `Connection: close` + gövde sonu = akış sonu; ara belleğe alma.
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            # read1(), read() DEĞİL: read(4096) soketten 4096 bayt gelene kadar
            # bloklar, yani kısa bir olay (birkaç yüz bayt) tamponda bekler ve
            # canlı tablo gecikir. read1() elde ne varsa hemen döndürür.
            while True:
                chunk = resp.read1(4096)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        else:
            payload = resp.read()
            # Content-Length'i biz koyuyoruz: yukarıdan gelen değer gzip'li
            # gövdenin uzunluğuydu ve olduğu gibi geçerli (gövdeye dokunmuyoruz).
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

    def log_message(self, fmt: str, *args) -> None:
        # journal'ı sel gibi doldurmamak için tek satır, tarih yok (journal
        # zaten zaman damgası koyuyor).
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


class Server(ThreadingHTTPServer):
    # Varsayılan dinleme kuyruğu 5. Yalnız loopback konuştuğu için bu sayı
    # kâğıt üstünde yeter -- ama SSE bağlantısı bir iş parçacığını ömrü boyunca
    # tutuyor, yani eşzamanlı açık sekme sayısı kuyruğu doldurabilir. 128
    # bedava; bir reddedilen bağlantı tarayıcıda boş sayfa demek.
    request_queue_size = 128


def main() -> int:
    server = Server((HOST, PORT), Handler)
    server.daemon_threads = True
    print("f1-edge %s:%d -> %s" % (
        HOST, PORT, ", ".join("%s:%d" % (p, n) for p, _nm, n in ROUTES)),
        flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

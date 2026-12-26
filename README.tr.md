# F1 Agentic Analyst

[![Testler](https://github.com/atomsneak/f1-agentic-analyst/actions/workflows/test.yml/badge.svg)](https://github.com/atomsneak/f1-agentic-analyst/actions/workflows/test.yml)
[![Sürüm](https://img.shields.io/github/v/release/atomsneak/f1-agentic-analyst?color=e10600)](https://github.com/atomsneak/f1-agentic-analyst/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://www.python.org/)
[![Lisans: MIT](https://img.shields.io/badge/license-MIT-2ecc71)](LICENSE)

[English](README.md) · **Türkçe** · [Mimari Notlar](docs/ARCHITECTURE.md) · [Güvenlik](SECURITY.md) · [Yazı](https://cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti)

Local-first Formula 1 yarış strateji analisti — canlı timing yakalama, stint ve fark analizi, şampiyona puan durumu ve **tek bir SQLite arşivini** paylaşan OpenAI-uyumlu AI stratejist.

> **Arayüz dili notu:** Tarayıcı diline göre **Türkçe / İngilizce** otomatik seçilir; başlık çubuğunda tek tıkla **TR / EN** geçişi vardır (`?lang=en|tr`). AI asistan sorulan dilde yanıt verir.
>
> **Kendi anahtarın, kendi makinende.** Koda gömülü sağlayıcı yoktur, telemetri gönderilmez, yazarın hiçbir altyapısına bağlanılmaz. **⚙ AI** düğmesinden (ya da `F1_AI_*` ortam değişkenlerinden) kendi sağlayıcını girene kadar AI tarafı tamamen atıl kalır. Anahtar yalnızca yerel `data/f1dash.db` (`0600`) dosyasında tutulur ve tarayıcıya asla geri gönderilmez.

### Neden bu proje var?

- **Bulut yok, Docker yok, pandas/scipy yok:** Saf Python 3.10+ (`FastAPI` + yerleşik `sqlite3`) ve sade JS/SVG. Saniyeler içinde kurulur.
- **LLM'den önce deterministik matematik:** Yakıt düzeltmeli Theil-Sen lastik aşınması, pit penceresi çıkış tahmini, sektör renkleri, MED8/TREND ve geçici puan hesabı Python'da yapılır; model sayı uydurmak yerine ölçüleni yorumlar.
- **Kendi OpenAI uyumlu anahtarın veya anahtarsız yerel Ollama:** OpenAI, OpenRouter, Gemini, DeepSeek, Groq, Ollama ve LM Studio hazır preset'leri; tek tık profil geçişi.
- **Çift dilli & çevrimdışı PWA:** Otomatik TR/EN algılama, masaüstü/telefon kurulumu, dürüst çevrimdışı/eksik veri rozetleri.

---

## Ekran Görüntüleri

*(Sentetik demo veritabanından alınmıştır — gerçek telemetri, API anahtarı veya kişisel veri içermez.)*

| Hafta Sonu ve Seans Kartları | Canlı Timing ve AI Stratejist |
|---|---|
| ![Hafta sonu seçici ve seans kartları](docs/screenshots/weekend.png) | ![Sektör renkli canlı tablo ve AI sohbet](docs/screenshots/live.png) |

| Arşiv Strateji Şeridi ve Tempo Grafikleri |
|---|
| ![Arşiv lastik stratejisi şeridi, fark ve tur grafikleri](docs/screenshots/archive.png) |

---

## Dört Yüzey, Tek Arşiv

Dört yüzey `data/f1dash.db` (WAL) dosyasını paylaşan bağımsız FastAPI süreçleridir. Ayrı süreçler, ağır arşiv hesaplarının ve dış isteklerin canlı veri yakalama döngüsünü durdurmasını engeller.

| Yüzey | Varsayılan Adres | Amaç | Yazar mı? |
|---|---|---|---|
| **Hafta Sonu** (`welcome_app.py`) | `http://127.0.0.1:8103` | Hafta sonu seçici ve dürüst 5 durumlu seans kartları (`done`, `live`, `scheduled`, `empty`, `missing`) | Salt okunur |
| **Canlı** (`server.py`) | `http://127.0.0.1:8099` | Canlı sıralama, S1–S3 sektör renkleri, hava durumu, yarış kontrolü, geçici puan durumu, SSE sohbet | Canlı kayıt + sohbet |
| **Arşiv** (`archive.py`) | `http://127.0.0.1:8100` | Geçmiş seanslar: lastik strateji şeridi, fark grafiği, tur süresi dağılımı, kapsamlı AI sohbet | Yalnız sohbet |
| **Puan Durumu** (`standings_app.py`) | `http://127.0.0.1:8101` | Çevrimdışı açılabilen resmî sürücü ve marka sıralaması önbelleği | Yalnız puan önbelleği |

İsteğe bağlı tek kökenli yönlendirici (`edge.py`, loopback `127.0.0.1:8102`), yol öneklerini (`/f1/`, `/f1/canli/`, `/f1/arsiv/`, `/f1/puan/`) dört porta ara belleksiz SSE aktarımıyla eşler. Varsayılan olarak başlatılmaz; hiçbir yüzey ona bağımlı değildir.

---

## Öne Çıkan Özellikler

- **Tek SQLite gerçeği (`store.py`):** Tüm ham SQL tek modüldedir; yüzeyler aynı MED8/TREND, sektör, ceza ve puan hesabını paylaşır (`analysis.py`, `points.py`, `penalties.py`, `weekend.py`).
- **Kanıt odaklı AI sohbet (`chat_request.py`, `stint_analytics.py`):** Deterministik ön yönlendirme, kapsam çipleri (`@fp1`, `@q`, `@all`), yakıt düzeltmeli Theil-Sen lastik aşınma eğimi, pit penceresi çıkış tahmini, sıralama tur projeksiyonu (`PROJ`), düşünme sinyalli SSE akışı, her brifingde hafta sonu kart durumları (`card_states_block`) ve satır izlenebilirliği (`race_id` + kare zaman aralığı).
- **Canlı strateji görselleri (`track_map.py`, `index.html`, `archive.html`):** Yayın gecikmesi (`0–180 sn` spoiler tamponu), ayarlanabilir pit-kayıplı interaktif Pit Penceresi halkası, sektör bayraklı tahmini pist haritası ve frozen-clock backtest CLI (`./run.sh backtest`).
- **Kendi sağlayıcını getir (`ai_config.py`):** Tek tık preset'ler (OpenAI, OpenRouter, Gemini, DeepSeek, Groq, Ollama, LM Studio), `+ Yeni` profil ekleme, tek tık aktif profil geçişi, yerel modeller için anahtarsız loopback desteği, `0600` saklama, SHA-256 parmak izi (`sha:…`) ve hata gövdesinde `scrub()` temizliği.
- **Güvenlik sertleştirmesi:** `check_base_url()` + `safe_urlopen()`, HTTP dışı şemaları, bulut metadata uçlarını, özel ağları (opt-in yoksa) ve tüm HTTP `3xx` yönlendirmelerini reddeder. Yazma/probe uçları `Sec-Fetch-Site` / `Origin` tabanlı CSRF korumalıdır.
- **Kurulabilir çevrimdışı PWA (`pwa.py`):** İçerik hash'li service worker önbellek sürümü, göreli manifest ve dürüst çevrimdışı rozeti.
- **Tamamlama ve denetim araçları (`tools/`):** OpenF1 arşiv tamamlama, brifing kapsam denetimi ve kaymış sektör tur onarımı.

---

## Hızlı Başlangıç

**Python 3.10+** ve `requirements.txt` paketleri yeterlidir. Node, derleme adımı veya harici veritabanı sunucusu gerekmez.

```bash
git clone https://github.com/atomsneak/f1-agentic-analyst.git
cd f1-agentic-analyst

# Tek komutla kurulum (uv varsa onu, yoksa python3 -m venv kullanır):
./run.sh setup

# Sentetik 5 seanslık demo hafta sonuyla hemen dene (gerçek veri/anahtar yok):
./run.sh demo

# Önerilen: 4 yüzeyi tek komutla birlikte başlat (isteğe bağlı :8102 yönlendirici için --edge ekle)
./run.sh all

# Ya da tek tek başlat:
./run.sh            # Canlı        http://127.0.0.1:8099
./run.sh archive    # Arşiv        http://127.0.0.1:8100
./run.sh standings  # Puan Durumu  http://127.0.0.1:8101
./run.sh welcome    # Hafta Sonu   http://127.0.0.1:8103
```

> **Debian/Ubuntu notu:** `python3 -m venv` `No module named ensurepip` hatası verirse `sudo apt install python3-venv` kur ya da [`uv`](https://docs.astral.sh/uv/) kullan (`uv venv .venv && uv pip install -r requirements.txt`).
>
> **Özel portlar:** Mevcut `8099–8103` kurulumuyla çakışmadan ikinci bir örnek çalıştırmak için `F1_WELCOME_PORT=19103 F1_PORT=19099 F1_ARCHIVE_PORT=19100 F1_STANDINGS_PORT=19101 ./run.sh all` yaz — üst menü bağlantıları otomatik güncellenir.

Canlı veya Arşiv sohbet başlığındaki **⚙ AI** düğmesinden kendi sağlayıcını gir:

| Alan | Örnek |
|---|---|
| Base URL | `https://api.openai.com/v1`, `https://openrouter.ai/api/v1`, `http://127.0.0.1:11434/v1` |
| Model | `gpt-4o-mini`, `anthropic/claude-sonnet-4`, `llama3.1:8b` |
| API anahtarı | Kendi anahtarın (yalnız yerelde `data/f1dash.db` içinde saklanır) |

### İsteğe Bağlı Ortam Değişkenleri

| Değişken | Varsayılan | Amaç |
|---|---|---|
| `F1_AI_BASE` / `F1_AI_MODEL` / `F1_AI_KEY` | boş | Sağlayıcıyı SQLite yerine ortam değişkeninden tanımla |
| `F1_AI_ALLOW_PRIVATE` | kapalı | `1` verilirse RFC1918 özel ağ LLM adreslerine izin verir (loopback hep açıktır) |
| `F1_ALLOWED_ORIGINS` | boş | CSRF/Origin korumasında kabul edilecek ek kaynaklar (virgülle ayrılmış) |
| `F1_DASH_DB` | `data/f1dash.db` | SQLite dosya yolunu değiştir (test / demo için) |
| `F1_HOST` | `127.0.0.1` | Dört yüzeyin dinleme adresi (kimlik doğrulama yoksa loopback'te tut) |
| `F1_HUB_URL` / `F1_HUB_LABEL` | boş | `shell.js`'in ürettiği isteğe bağlı dış portal (`⌂`) bağlantısı |
| `F1_EDGE_HOST` / `F1_EDGE_PORT` | `127.0.0.1` / `8102` | İsteğe bağlı `edge.py` yönlendiricisinin adresi ve portu |

---

## Testler

```bash
# Python birim testleri (242 test, stdlib unittest, sıfır ResourceWarning)
.venv/bin/python -W error::ResourceWarning -m unittest discover -s tests -p 'test_*.py'

# Tarayıcı tarafı JS mantık testleri (yalnız Node yerleşikleri, npm install yok)
node tests/ui_test.js        # 88 test
node tests/welcome_test.js   # 19 test

# Gerçek arşiv kopyası üzerinde smoke test (isteğe bağlı)
.venv/bin/python tests/smoke_real_db.py --welcome
```

CI her push ve PR'da Python (`unittest discover`) ve JS (`ui_test.js`, `welcome_test.js`) paketlerini otomatik koşar. `tests/layout_test.js` ve `tests/pwa_test.js` yerel `chrome-headless-shell` ikilisi ister; yoksa atlanır.

---

## Dosya Yapısı

```
server.py              canlı yakalama + API (frames tablosunun tek yazarı)
archive.py             arşiv tarayıcısı (salt okunur + sohbet)
standings_app.py       puan durumu yüzeyi (önbellekli, çevrimdışı açılır)
welcome_app.py         hafta sonu seçici + seans kart ızgarası
edge.py                isteğe bağlı /f1 yol öneki -> port yönlendiricisi
store.py               ortak SQLite katmanı (tüm SQL burada)
analysis.py            MED8/TREND, sektör, köken bilgisi, LLM brifingi
chat_request.py        canlı ve arşivin paylaştığı tek sohbet hattı
ai_config.py           sağlayıcı profilleri, SSRF/CSRF koruması, /api/ai
weekend.py / scope.py  hafta sonu defteri, kart durumları, @kapsam çözümü
points.py / standings.py / penalties.py / routing.py
pwa.py                 ortak PWA manifest, SW cache hash, hub meta etiketleri
static/                ortak theme.css, shell.js, sw.js, icons/
tools/                 backfill_openf1.py, audit_coverage.py, fix_sector_laps.py, shot.js
tests/                 Python unittest + Node DOM testleri + smoke test
docs/ARCHITECTURE.md   derin mimari ve ölçüm notları (İngilizce)
```

---

## Güvenlik ve Yasal Notlar

- **Güvenlik modeli, SSRF/CSRF kuralları ve bildirim:** [SECURITY.md](SECURITY.md)
- **Derin mimari ve mühendislik gerekçeleri:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Geliştirme hikâyesi ve backtest ölçümleri:** [cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti](https://cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti)
- **Lisans:** [MIT](LICENSE) — yalnızca kaynak kodunu kapsar.
- **Formula 1 ile resmi bağı yoktur:** *Formula 1*, *F1* ve ilgili markalar Formula One Licensing B.V.'ye aittir. Canlı timing akışı ve üçüncü taraf API'ler kendi koşullarına tabidir; ayrıntı için [docs/ARCHITECTURE.md#license-sources-and-legal-notes](docs/ARCHITECTURE.md#license-sources-and-legal-notes).

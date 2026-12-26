#!/usr/bin/env bash
# Launchers. The system python has no fastapi, so a local venv holds the deps.
#
#   ./run.sh setup      -> create .venv and install dependencies (uv or venv)
#   ./run.sh all        -> start all 4 surfaces together (add --edge for :8102)
#   ./run.sh demo       -> seed a synthetic 5-session demo DB and launch all 4 surfaces
#   ./run.sh welcome    -> http://127.0.0.1:8103   weekend picker + session cards
#   ./run.sh            -> http://127.0.0.1:8099   live timing capture (writer)
#   ./run.sh archive    -> http://127.0.0.1:8100   past-race analysis (read-only)
#   ./run.sh standings  -> http://127.0.0.1:8101   championship standings (cached, offline)
#   ./run.sh backfill   -> tools/backfill_openf1.py (add --list, --race-id, --phase)
#   ./run.sh backtest   -> tools/backtest_deg.py (frozen-clock tyre deg backtest)
#   ./run.sh test       -> unit tests + real-DB smoke test
#
# Normally you don't start these by hand: systemd user units keep both surfaces
# up and restart them after a crash (see README.md).
#
# Recreate the venv if it is missing:
#   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-live}" = "setup" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv
    uv pip install -r requirements.txt
  else
    python3 -m venv .venv || true
    if [ ! -x .venv/bin/pip ]; then
      rm -rf .venv
      echo "Hata: python3-venv (ensurepip) bulunamadı." >&2
      echo "Çözüm (Debian/Ubuntu): sudo apt install python3-venv" >&2
      echo "Ya da uv kurup tekrar çalıştır: https://docs.astral.sh/uv/" >&2
      exit 1
    fi
    .venv/bin/pip install -r requirements.txt
  fi
  echo "Hazır. Başlatmak için: ./run.sh all"
  exit 0
fi

[ -x .venv/bin/python ] || { echo "venv yok — kurmak için: ./run.sh setup" >&2; exit 1; }

case "${1:-live}" in
  all)
    WITH_EDGE=0
    if [ "${2:-}" = "--edge" ]; then
      WITH_EDGE=1
    fi
    PIDS=()
    cleanup() {
      trap - INT TERM EXIT
      for pid in "${PIDS[@]:-}"; do
        kill "$pid" 2>/dev/null || true
      done
      wait 2>/dev/null || true
    }
    trap cleanup INT TERM EXIT

    .venv/bin/python welcome_app.py & PIDS+=($!)
    .venv/bin/python server.py & PIDS+=($!)
    .venv/bin/python archive.py & PIDS+=($!)
    .venv/bin/python standings_app.py & PIDS+=($!)
    if [ "$WITH_EDGE" -eq 1 ]; then
      .venv/bin/python edge.py & PIDS+=($!)
    fi

    echo "F1 Agentic Analyst started:"
    echo "  Weekend   -> http://${F1_HOST:-127.0.0.1}:${F1_WELCOME_PORT:-8103}"
    echo "  Live      -> http://${F1_HOST:-127.0.0.1}:${F1_PORT:-8099}"
    echo "  Archive   -> http://${F1_HOST:-127.0.0.1}:${F1_ARCHIVE_PORT:-8100}"
    echo "  Standings -> http://${F1_HOST:-127.0.0.1}:${F1_STANDINGS_PORT:-8101}"
    if [ "$WITH_EDGE" -eq 1 ]; then
      echo "  Edge      -> http://${F1_EDGE_HOST:-127.0.0.1}:${F1_EDGE_PORT:-8102}/f1/"
    fi
    echo "Press Ctrl+C to stop all surfaces."
    wait ;;
  demo)
    DEMO_DB="${F1_DEMO_DB:-/tmp/f1-agentic-demo/demo.db}"
    .venv/bin/python tools/seed_demo.py --db "$DEMO_DB"
    export F1_DASH_DB="$DEMO_DB"
    export F1_HUB_URL=""
    PIDS=()
    cleanup() {
      trap - INT TERM EXIT
      for pid in "${PIDS[@]:-}"; do
        kill "$pid" 2>/dev/null || true
      done
      wait 2>/dev/null || true
    }
    trap cleanup INT TERM EXIT

    .venv/bin/python welcome_app.py & PIDS+=($!)
    .venv/bin/python server.py & PIDS+=($!)
    .venv/bin/python archive.py & PIDS+=($!)
    .venv/bin/python standings_app.py & PIDS+=($!)

    echo "F1 Agentic Analyst SYNTHETIC DEMO started (DB: $DEMO_DB):"
    echo "  Weekend   -> http://${F1_HOST:-127.0.0.1}:${F1_WELCOME_PORT:-8103}"
    echo "  Live      -> http://${F1_HOST:-127.0.0.1}:${F1_PORT:-8099}"
    echo "  Archive   -> http://${F1_HOST:-127.0.0.1}:${F1_ARCHIVE_PORT:-8100}"
    echo "  Standings -> http://${F1_HOST:-127.0.0.1}:${F1_STANDINGS_PORT:-8101}"
    echo "Press Ctrl+C to stop all demo surfaces."
    wait ;;
  live)      exec .venv/bin/python server.py ;;
  archive)   exec .venv/bin/python archive.py ;;
  standings) exec .venv/bin/python standings_app.py ;;
  welcome)   exec .venv/bin/python welcome_app.py ;;
  test)
    # Unit tests need no database; the smoke test copies the real one and works
    # on the copy, so running this can never damage the archive.
    .venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v || exit 1
    # Browser-side behaviour (panel, keyboard offset, fetchJSON, column order)
    # then real-browser layout measurement. The second one needs the services
    # running and chrome-headless-shell installed; it skips itself otherwise.
    if command -v node >/dev/null 2>&1; then
      node tests/ui_test.js || exit 1
      node tests/layout_test.js || exit 1
      # PWA: gerçek service worker ile kurulum + çevrimdışı açılış.
      node tests/pwa_test.js || exit 1
      # Hafta sonu yüzeyi: kart açılabilirliği, dürüst sayı sözcükleri, mobil grid.
      node tests/welcome_test.js || exit 1
    else
      echo "node yok: tarayıcı tarafı testler atlandı" >&2
    fi
    exec .venv/bin/python tests/smoke_real_db.py --welcome ;;
  backfill) shift; exec .venv/bin/python tools/backfill_openf1.py "$@" ;;
  backtest) shift; exec .venv/bin/python tools/backtest_deg.py "$@" ;;
  *) echo "kullanım: $0 [setup|all [--edge]|demo|live|archive|standings|welcome|test|backfill|backtest ...]" >&2; exit 2 ;;
esac

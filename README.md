# F1 Agentic Analyst

[![Tests](https://github.com/atomsneak/f1-agentic-analyst/actions/workflows/test.yml/badge.svg)](https://github.com/atomsneak/f1-agentic-analyst/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/atomsneak/f1-agentic-analyst?color=e10600)](https://github.com/atomsneak/f1-agentic-analyst/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ecc71)](LICENSE)

**English** · [Türkçe](README.tr.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Build Story (TR + EN TL;DR)](https://cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti)

Local-first Formula 1 race strategy analyst — live timing capture, stint & gap analysis, championship standings, and an OpenAI-compatible AI strategist sharing **one SQLite archive**.

> **UI language note:** Auto-detects **English / Turkish** from your browser language, with a one-click **TR / EN** toggle in the header (or `?lang=en|tr`). The AI assistant responds in the language of your question.
>
> **Your own key, on your own machine.** No provider is embedded, no telemetry is sent, and no author infrastructure is contacted. Until you configure your own AI provider via **⚙ AI** (or `F1_AI_*` env vars), the app is completely inert for AI requests. Keys stay in local `data/f1dash.db` (`0600`) and are never echoed back to the browser.

### Why this exists

- **Zero cloud, zero Docker, zero pandas/scipy:** Plain Python 3.10+ (`FastAPI` + stdlib `sqlite3`) and vanilla JS/SVG. Clones and runs in seconds.
- **Deterministic math before LLM prose:** Fuel-corrected Theil-Sen tyre degradation, pit-window rejoin projections, sector colours, MED8/TREND, and provisional points are computed in Python so the model quotes numbers instead of inventing them.
- **BYO OpenAI or keyless local Ollama:** Built-in presets for OpenAI, OpenRouter, Gemini, DeepSeek, Groq, Ollama, and LM Studio — switch active profiles in one click.
- **Bilingual & offline-first PWA:** Auto TR/EN browser detection, installable on desktop/phone, honest offline/missing-data badges.

---

## Screenshots

*(Captured from a synthetic demo database — zero real telemetry, zero API keys, zero personal data.)*

| Weekend & Session Cards | Live Timing & AI Strategist |
|---|---|
| ![Weekend picker and session cards](docs/screenshots/weekend.png) | ![Live timing table with sector colours and AI chat](docs/screenshots/live.png) |

| Archive Strategy Strip & Pace Charts |
|---|
| ![Archive strategy strip, gap evolution, and lap distribution](docs/screenshots/archive.png) |

---

## Four Surfaces, One Archive

All four surfaces are independent FastAPI processes sharing `data/f1dash.db` (WAL). Separating processes isolates heavy archive calculations and external fetches from the live timing capture loop.

| Surface | Default URL | Purpose | Writes |
|---|---|---|---|
| **Weekend** (`welcome_app.py`) | `http://127.0.0.1:8103` | Weekend picker and honest 5-state session cards (`done`, `live`, `scheduled`, `empty`, `missing`) | Read-only |
| **Live** (`server.py`) | `http://127.0.0.1:8099` | Live timing table, S1–S3 sector colours, weather, race control, provisional standings, SSE chat | Live capture + chat |
| **Archive** (`archive.py`) | `http://127.0.0.1:8100` | Past sessions: tyre strategy strip, gap evolution, lap-time distribution, scoped AI chat | Chat only |
| **Standings** (`standings_app.py`) | `http://127.0.0.1:8101` | Official driver & constructor championship tables cached for offline launch | Standings cache only |

An optional single-origin router (`edge.py`, loopback `127.0.0.1:8102`) maps path prefixes (`/f1/`, `/f1/canli/`, `/f1/arsiv/`, `/f1/puan/`) to the four ports with unbuffered SSE streaming. It is not started by default and no surface depends on it.

---

## Key Capabilities

- **One SQLite truth (`store.py`):** All SQL lives in one module; surfaces share identical MED8/TREND, sector, penalty, and points math (`analysis.py`, `points.py`, `penalties.py`, `weekend.py`).
- **Evidence-first AI chat (`chat_request.py`, `stint_analytics.py`):** Deterministic pre-routing, cross-session scope chips (`@fp1`, `@q`, `@all`), fuel-corrected Theil-Sen tyre degradation, pit-window rejoin projections, qualifying push-lap projection (`PROJ`), streamed SSE responses with thinking-token heartbeats, weekend card states in every briefing (`card_states_block`), and row traceability (`race_id` + frame timestamp bounds).
- **Live strategy visuals (`track_map.py`, `index.html`, `archive.html`):** Broadcast spoiler delay (`0–180s` ring buffer), interactive Pit Window ring ("Circle of Doom" with adjustable pit loss), estimated circuit track map with sector flag colouring, and a frozen-clock backtest CLI (`./run.sh backtest`).
- **BYO OpenAI-compatible provider (`ai_config.py`):** One-click presets (OpenAI, OpenRouter, Gemini, DeepSeek, Groq, Ollama, LM Studio), `+ New` profile creation, one-click active profile switching, keyless loopback support for local models, owner-only key storage (`0600`), SHA-256 fingerprint hints (`sha:…`), and error scrubbing.
- **Security hardening:** `check_base_url()` + `safe_urlopen()` block non-HTTP schemes, cloud metadata endpoints, private ranges (unless opted in), and all HTTP `3xx` redirects. State-changing/probe routes enforce same-origin CSRF checks (`Sec-Fetch-Site` / `Origin`).
- **Installable offline-first PWA (`pwa.py`):** Content-hashed service-worker cache names, relative manifests, and honest offline badges on all four surfaces.
- **Backfill & coverage tools (`tools/`):** Restore missing sessions from OpenF1, audit briefing coverage, and repair shifted sector lap rows.

---

## Quick Start

Requires **Python 3.10+** and the packages in `requirements.txt`. No Node, build step, or external database server is needed.

```bash
git clone https://github.com/atomsneak/f1-agentic-analyst.git
cd f1-agentic-analyst

# One-command setup (uses uv if installed, otherwise python3 -m venv):
./run.sh setup

# Try it immediately with a synthetic 5-session demo weekend (zero real data/keys):
./run.sh demo

# Recommended: start all 4 surfaces together (add --edge for optional :8102 router)
./run.sh all

# Or start individual surfaces:
./run.sh            # Live       http://127.0.0.1:8099
./run.sh archive    # Archive    http://127.0.0.1:8100
./run.sh standings  # Standings  http://127.0.0.1:8101
./run.sh welcome    # Weekend    http://127.0.0.1:8103
```

> **Debian/Ubuntu note:** If `python3 -m venv` fails with `No module named ensurepip`, install `sudo apt install python3-venv` or use [`uv`](https://docs.astral.sh/uv/) (`uv venv .venv && uv pip install -r requirements.txt`).
>
> **Custom ports:** To run a second instance without colliding with `8099–8103`, pass `F1_WELCOME_PORT=19103 F1_PORT=19099 F1_ARCHIVE_PORT=19100 F1_STANDINGS_PORT=19101 ./run.sh all` — top navigation links rewrite automatically.

Open **⚙ AI** in the Live or Archive chat header to add your provider:

| Field | Example |
|---|---|
| Base URL | `https://api.openai.com/v1`, `https://openrouter.ai/api/v1`, `http://127.0.0.1:11434/v1` |
| Model | `gpt-4o-mini`, `anthropic/claude-sonnet-4`, `llama3.1:8b` |
| API key | Your key (stored only locally in `data/f1dash.db`) |

### Optional Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `F1_AI_BASE` / `F1_AI_MODEL` / `F1_AI_KEY` | empty | Pre-seed an AI provider from the environment instead of SQLite |
| `F1_AI_ALLOW_PRIVATE` | unset | Set to `1` to allow RFC1918 private-network LLM endpoints (loopback is always allowed) |
| `F1_ALLOWED_ORIGINS` | unset | Comma-separated extra origins accepted by the CSRF/Origin guard |
| `F1_DASH_DB` | `data/f1dash.db` | Override the SQLite database path (useful for testing or demos) |
| `F1_HOST` | `127.0.0.1` | Bind host for the four surfaces (keep loopback unless protected by auth) |
| `F1_HUB_URL` / `F1_HUB_LABEL` | unset | Optional outer portal return link (`⌂`) rendered by `shell.js` |
| `F1_EDGE_HOST` / `F1_EDGE_PORT` | `127.0.0.1` / `8102` | Bind address for the optional `edge.py` path-prefix router |

---

## Testing

```bash
# Python unit tests (242 tests, stdlib unittest, zero ResourceWarning)
.venv/bin/python -W error::ResourceWarning -m unittest discover -s tests -p 'test_*.py'

# Browser-side JS logic tests (Node built-ins only, no npm install)
node tests/ui_test.js        # 88 checks
node tests/welcome_test.js   # 19 checks

# Smoke test against a throw-away copy of a real archive DB (optional)
.venv/bin/python tests/smoke_real_db.py --welcome
```

CI runs Python (`unittest discover`) and JS (`ui_test.js`, `welcome_test.js`) automatically on every push and pull request. `tests/layout_test.js` and `tests/pwa_test.js` require a local `chrome-headless-shell` binary and self-skip when absent.

---

## Project Layout

```
server.py              live capture + API (sole writer to frames)
archive.py             archive browser (read-only + chat)
standings_app.py       championship standings surface (cached, offline-first)
welcome_app.py         weekend picker + session card grid
edge.py                optional /f1 path-prefix -> port router
store.py               shared SQLite layer (all SQL lives here)
analysis.py            MED8/TREND, sectors, provenance, LLM briefing
chat_request.py        single chat pipeline shared by live and archive
ai_config.py           provider profiles, SSRF guard, CSRF guard, /api/ai
weekend.py / scope.py  weekend ledger, card states, @scope resolution
points.py / standings.py / penalties.py / routing.py
pwa.py                 shared PWA manifests, SW cache hashing, hub meta tags
static/                shared theme.css, shell.js, sw.js, icons/
tools/                 backfill_openf1.py, audit_coverage.py, fix_sector_laps.py, shot.js
tests/                 Python unittest + Node DOM tests + smoke test
docs/ARCHITECTURE.md   deep engineering & design notes
```

---

## Security & Legal

- **Security model, SSRF rules, CSRF guard & vulnerability reporting:** [SECURITY.md](SECURITY.md)
- **Deep architecture & measured rationale:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Build story & measured backtest notes:** [cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti](https://cetinserhat.com/blog/bulutsuz-pandassiz-f1-strateji-analisti) *(Turkish with English TL;DR)*
- **License:** [MIT](LICENSE) — covers the source code only.
- **Not affiliated with Formula 1:** *Formula 1*, *F1*, and related marks are trademarks of Formula One Licensing B.V. Live timing feeds and third-party APIs carry their own terms; see [docs/ARCHITECTURE.md#license-sources-and-legal-notes](docs/ARCHITECTURE.md#license-sources-and-legal-notes).

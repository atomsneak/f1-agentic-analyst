# Security Policy

## Scope and Threat Model

F1 Agentic Analyst is designed to be **local-first**: the four surfaces bind to
`127.0.0.1` by default, send no telemetry, and let the user choose their own AI
provider and key.

The following setups are **out of scope** and not guaranteed by this repository:

- Exposing the app directly to the internet without authentication. The UI has no
  login or session layer; if you expose it externally, put it behind a reverse
  proxy with authentication (for example Cloudflare Access or SSO).
- Multi-tenant deployments. Provider profiles and the race archive are built for
  a single user; sharing one instance exposes chats and profile metadata to all
  visitors.
- Third-party provider data handling. API keys and chat prompts are sent only to
  the provider you configure; that provider's retention policy applies.

## API Key Protection

| Area | Behavior |
|---|---|
| Storage | `data/f1dash.db`, tightened to mode `0600` (including `-wal`, `-shm`, and `data/` directory at `0700`) after saving a key |
| Browser responses | Never returned. Only `has_key` and a short SHA-256 fingerprint (`sha:29b1d4`) are exposed |
| Logs & errors | Provider error bodies pass through `ai_config.scrub()` before truncation and output |
| Environment option | `F1_AI_KEY` — keep the key in your environment instead of SQLite if preferred |
| Deletion | Deleting a profile removes the row (and key) from SQLite |

If you believe a key has been exposed, **revoke it in your provider's dashboard
first**; deleting the local file does not invalidate a leaked credential.

## SSRF Protection & Redirect Blocking

`base_url` is user-supplied input that the server fetches. Both
`ai_config.check_base_url()` and `ai_config.safe_urlopen()` enforce:

- Only `http://` and `https://` schemes (`file://`, `ftp://`, `gopher://`, etc. are rejected)
- Cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`, `metadata`, `instance-data`) are always refused
- Link-local, multicast, reserved, and unspecified IP ranges are always refused
- RFC1918 private networks are refused unless `F1_AI_ALLOW_PRIVATE=1` is explicitly set
- **All HTTP 3xx redirects are blocked** (`_NoRedirectHandler`), closing redirect-based SSRF bypasses and preventing `Authorization: Bearer` headers from leaking to another host

Loopback (`127.0.0.1`, `localhost`) is intentionally allowed so local Ollama,
llama.cpp, or LM Studio servers work out of the box.

## Localhost CSRF / Origin Protection

State-changing and probe endpoints enforce same-origin validation via
`ai_config.require_same_origin`:

- `POST /api/ai`, `POST /api/ai/default`, `DELETE /api/ai`, `POST /api/ai/test`
- `POST /api/chat`, `POST /api/chat/stream`, `DELETE /api/chat`, `POST /api/chat/import`
- `POST /api/prefs`

Browser requests carrying `Sec-Fetch-Site` other than `same-origin`/`none`, a
foreign `Origin`, `Origin: null`, or a foreign `Referer` are rejected with HTTP
`403`. `X-Forwarded-Host` is trusted **only** when the peer address is loopback
(supporting single-origin reverse proxies such as `edge.py`). Additional origins
can be allowlisted via `F1_ALLOWED_ORIGINS`. Non-browser clients without origin
headers (`curl`, CLI scripts) remain permitted.

## Reporting a Vulnerability

Please **do not open a public issue** for a security vulnerability or secret leak.
Use GitHub's private vulnerability reporting (*Security → Advisories → Report a
vulnerability*) or contact the repository owner privately.

If reporting a key leak, never include the raw credential — share the file path,
line number, and a **SHA-256** digest instead.

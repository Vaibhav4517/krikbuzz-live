# Krikbuzz Live

[Open the live match](https://krikbuzz-live-71e4.onrender.com/) · [Architecture and data model](ARCHITECTURE.md) · [Walkthrough](docs/WALKTHROUGH.md)

## Test logins

* **Guest** — Open the live link in a private window. Scores, the scorecard, leaderboard and Ask the match work without signing in.
* **Fan** — Choose **Sign in → Create account**. Use a unique email, a display name and a new password of at least eight characters. Sign out and sign back in with those credentials to test login. Submit a prediction before the displayed over starts. A second pick for the same over is rejected.
* **Local test account** — On an empty local database, create `fan@example.org` with `password01` to reproduce the contract test fixture. These sample credentials are not provisioned on the public server.
* **Admin** — On your own local database, run `python -m backend.manage --admin fan@example.org` after creating the test account. Sign in again and open the account menu to simulate a delivery. Admin access on the public service is restricted.

## Feature status

| Area | Verification and limits |
| --- | --- |
| Accounts, predictions and chat | Contract tests cover bearer sessions, role checks, duplicate and late picks, scoring, moderation and rate limiting. Tests use isolated data. |
| Live feed and replay | On 27 Dec, all 50 public-site clients received five consecutive balls in each of two runs. Replay matched stored deliveries and continued in order. Both runs exceeded the one-second maximum for some balls. |
| AI | The live service returned a model-classified scorecard answer and three highlights. Cached mode reuses validated wording. Provider limits can leave the factual delivery line in place or delay chat moderation. |
| Redis and storage | The live service reported Redis connected. Two workers, failover and restart recovery were tested separately. The default Blueprint runs one web worker. |
| Mobile and bonus features | A fresh Chrome session loaded the public site, reloaded the scorecard offline and reconnected. Automated voice and notification checks used simulated browser events. Real microphone access and background delivery depend on device support and permission. |

The free Render worker can sleep when idle, pausing simulation until it wakes. To reproduce the live checks run `python -m tests.load_test https://krikbuzz-live-71e4.onrender.com` from a machine with a synchronized clock. The test measures elapsed time from the server's delivery timestamp to receipt by each client.

## AI usage log

| Tool | Where it was used | Checks |
| --- | --- | --- |
| OpenAI Codex | Assisted with the Python API, scoring, WebSocket replay, database and Redis integration, mobile client, deployment, debugging and documentation. | Python contract and recovery tests, JavaScript scoring tests, Chrome checks, Docker restart and public load tests. |
| Gemini | At runtime, selects commentary wording, classifies supported questions and chat, and ranks innings highlights. | The server validates outputs, calculates figures from stored data, rejects unsupported questions and handles timeouts. Tests include invalid model output and simulated quota errors. |

No provider credentials are needed for the local test suite. See [environment settings](.env.example) and the AI quota section below.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Vaibhav4517/krikbuzz-live)

The [Render setup steps](docs/DEPLOY.md#render) explain how to connect Atlas and where to enter secrets.

Before publishing, follow the [deployment checklist](docs/DEPLOY.md) for persistent storage, AI quota, HTTPS, readiness and the live-link test.

A simulated India vs Australia T20 with a live scoreboard, predictions, fan chat and a match assistant. The browser, REST API and WebSocket share one origin. Python 3.12, aiohttp, MongoDB Atlas or local SQLite, and vanilla JavaScript. No frontend build step.

## Project layout

| Folder | Contents |
|---|---|
| [frontend/](frontend/) | HTML, styles, browser JavaScript, images, icons, manifest and service worker |
| [backend/](backend/) | Python API, WebSockets, simulator, scoring, database adapters, AI, push notifications and dependencies |
| [tests/](tests/) | API, scorecard, browser, load and two-worker tests |
| [docs/](docs/) | [Code walkthrough and competition checklist](docs/WALKTHROUGH.md) |

Run commands from the project root. Keep the local `.env` beside `start.bat`. The backend serves only `frontend/` as static files, so a single server starts both parts.

## Try the match centre

* **Commentary** shows the current pair, last bowler and every delivery in the game. Filter for boundaries, wickets or extras.
* **Scorecard** shows both innings once the chase starts, including dismissals, bowling economy and fall of wickets. **Overs** charts the runs in each over. **Highlights** shows the most recently completed innings.
* **Predict** before the next over starts. Check **Leaderboard** for all-time points and your last five picks. One exact prediction earns 10 points, an adjacent bucket earns 3.
* **Ask the match** accepts questions such as “Who is on strike?”, “How many runs in this over?” and, during the chase, “What is the required run rate?” Try “Who will win?” to see a refusal.

## Run locally

On Windows with Python 3.12, extract the folder and run `start.bat`. Or run these commands from the project directory in PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt
.venv\Scripts\python -m backend.server
```

On Linux or macOS use `python3.12 -m venv .venv`, `source .venv/bin/activate`, `python -m pip install -r backend/requirements.txt` and `python -m backend.server`. Open http://localhost:8000. Keep the process running. The simulator starts automatically and resumes from the latest saved delivery. Use the environment's Python for every command below.

Anyone can view scores and ask questions. Use Sign in → Create account for chat and predictions. Passwords need eight characters. Sign up your own account first, then use `python -m backend.manage --admin your-email@example.com` locally to promote it. Use `--fan` to revert. There is no default admin password. The server reads the role on each request. Sign out and back in to refresh the account menu after promotion. Click your name to simulate one extra ball.

## Enable external services

### MongoDB Atlas

Set `MONGODB_URI` to the complete SRV connection string in the server's environment or the ignored local `.env`. The application uses `MONGODB_DB=krikbuzz_live` by default. Use a database account with read/write access to that database, URL-encode username and password components and [allow the server's outbound IP in Atlas](https://www.mongodb.com/docs/atlas/connect-to-database-deployment/). Keep the URI out of client code, logs and `.env.example`.

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m backend.manage --check-db
```

Startup creates indexes and initializes the demo on the selected database. MongoDB must support transactions, so use Atlas or a replica set. A configured but unreachable MongoDB stops startup. Leaving `MONGODB_URI` empty explicitly selects SQLite. Each backend has its own history and accounts. Switching does not upload or delete local data. All workers and the role management command should use the same settings.

### Gemini

For Gemini, create a key in [Google AI Studio](https://aistudio.google.com/api-keys) and run the following in a local PowerShell terminal.

```powershell
.venv\Scripts\python.exe -m backend.manage --setup-gemini
```

Paste the key at the hidden prompt. Setup sends one test question directly to Google's [chat completions endpoint](https://ai.google.dev/gemini-api/docs/openai) and saves the key to the ignored `.env` only if the model gives the expected answer. Restart the app after setup. On a host, use its environment secrets for `GEMINI_API_KEY`. This key takes priority over the other provider settings and always uses Google. The default model is `gemini-3.1-flash-lite`. Set `GEMINI_MODEL` to override it.

See `.env.example` for other options. Never commit credentials, private keys or the match database.

Run `python -m backend.manage --check-ai` to send one sample classification to the configured provider. This check bypasses local fallbacks. Without VAPID keys the bell offers browser notifications only while the page stays open.

* For another provider, leave `GEMINI_API_KEY` empty and set LLM_API_KEY, LLM_URL and LLM_MODEL for OpenAI-compatible chat completions. With no key the app uses local commentary, keyword matching and basic abuse filtering. This fallback alone does not meet the live AI rubric. Test a normal chat, an insult and an unsupported question before going live. The model receives delivery facts, questions and chat text. Do not enter private information.

### Bonus features

Use HTTPS or localhost. A phone connecting over a plain HTTP LAN address may lack the required browser features.

* **Wicket alerts** — For a fresh installation, run `python -m backend.manage --setup-push mailto:you@example.com` once with a real contact address or an HTTPS contact page. This writes a key pair to the ignored `.env` and preserves existing keys. Restart the server, sign in, tap the bell and grant notification permission. Tap again to turn alerts off. A notification includes the dismissed batter, bowler, score and over. With no working VAPID configuration, alerts are limited to an open page where notifications are supported.
* **Offline scorecard** — Open Scorecard while online. When the saved indicator appears, disconnect and reload. The app keeps the latest game, commentary, overs and available highlights on this device, with the last update time. Live controls resume after replay. Use Install app when offered or Add to Home Screen from the browser menu. The service worker only caches public frontend assets. Change its cache version when releasing new assets.
* **Voice questions** — In Ask the match, tap the mic, grant permission and ask “Who is the top scorer?” The mic shows a live transcript and submits the final question to the same API as typing. Tap again to cancel. Speech recognition uses English (India) and depends on the browser and its speech service. Typing remains available.

For deployment, provide the same `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY` and `VAPID_CONTACT` to every worker through server secrets. Compose reads all three from the root `.env`. Keep the keys stable across restarts. The optional `python -m tests.bonus_test` check needs Node.js with Playwright and Chromium installed. It uses temporary keys, simulated speech and push events, and a real offline browser reload.

### AI quota and recovery

The Render Blueprint sets `GEMINI_BACKUP_MODEL=gemini-3.5-flash-lite`. The backup uses the primary Gemini key unless you set `GEMINI_BACKUP_API_KEY` in the host's secret settings. Both credentials are sent only to Google's Gemini endpoint. Leave both backup settings empty to disable failover. A separate key is optional and does not increase the quota of its project.

After a timeout, connection error, rejected credential, missing model or transient provider error, the server tries the backup once if time and budget remain. Both attempts share the original timeout and count towards the same rolling request limit. HTTP 429 starts a cooldown without a second attempt. The realtime status endpoint reports the number of backup calls as `ai.backupRequests`. When both models are unavailable the original factual fallback still applies.

The default `AI_REQUESTS_PER_MINUTE=5` is a rolling limit per worker for all model features. Two workers can therefore start up to ten requests in a minute. Set the value according to your project's quota. Background commentary and recaps use the first three slots at the default setting, leaving two for questions and chat. Requests above the budget fall back immediately. A restart clears each worker's in-memory limits and cache.

* With `AI_COMMENTARY_MODE=cached`, commentary reuses validated model templates for equivalent delivery outcomes for up to 24 hours. With `AI_COMMENTARY_MODE=per_ball`, each delivery gets its own request when capacity is available. Every line uses the actual batter, bowler and outcome. If generation fails, the initial factual line stays in the feed.
* Matching questions and messages can reuse validated classification labels for ten minutes. Answers always use the current score snapshot. The cache contains digests and labels, never full chat messages or answers.
* For HTTP 429 the server waits at least 60 seconds and respects longer provider retry hints. Timeouts and HTTP 503 start with a ten-second pause. Repeated failures increase the pause. The next eligible request tests recovery. During an outage, the server accepts only verified messages and a small set of safe cheers. It returns 422 for blocked messages and 503 if it cannot check an unfamiliar message. The browser preserves unsent drafts.
* Check `/api/matches/demo/realtime` for the worker's `ai` state, cooldown in seconds, provider requests, cache hits and skipped requests. A full local budget shows `minute limit` until the next slot opens. The counters reset on restart. See [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) to check project quotas.

### Redis and two WebSocket workers

For local development, run Docker Desktop, set `REDIS_URL=redis://127.0.0.1:6379/0` in the root `.env` and run the following commands from the project root.

```powershell
docker compose up -d --wait redis
.venv\Scripts\python.exe -m backend.manage --check-redis
.venv\Scripts\python.exe -m tests.cluster_test --redis
```

The first command starts Redis on the loopback interface. The second sends a test notification and waits for it to return. The third starts two temporary app workers, checks that each receives Redis notifications and chat from the other, then restarts one and verifies replay. It uses isolated match data and disables AI calls.

* **One worker** — Run `start.bat`. Restart any previously running server to pick up changes to `.env`.
* **Two workers** — Stop any app already using ports 8000 or 8001, then run `docker compose up --build`. Open [worker one](http://localhost:8000) and [worker two](http://localhost:8001). Compose sets both containers to `redis://redis:6379/0`. Both use Atlas when configured or share a local SQLite volume. The inline keys from `--setup-push` work in both containers. If using a PEM file instead, mount it read-only on both workers. Use `docker compose exec first python -m backend.manage --admin your-email@example.com` to change roles.
* **Check the connection** — Open `/api/matches/demo/realtime` on each server. With Redis connected, `transport` is `redis`. The `published` and `received` counters cover notifications since that worker started. Only peer messages count as received. These counters are independent of ball sequence numbers.
* **Hosted workers** — Give both workers the same private Redis URL, `REDIS_CHANNEL` and database. Use the provider's TLS URL (`rediss://`) when available. Choose a distinct channel for each environment. The default channel is `krikbuzz:demo`.

Redis transports wake-up notifications. The durable event log supplies ordered messages and ball history. If Redis disconnects, the app reports `polling`, checks the database every 200 ms and automatically reconnects. An empty `REDIS_URL` selects polling only. Stop local containers with `docker compose down`.

## Verify

```sh
python -m unittest -v
node --test tests/score.test.js
python -m tests.cluster_test
python -m tests.cluster_test --redis
python -m tests.redis_failover
python -m pip install playwright
python -m playwright install chromium
python -m tests.browser_test
```

The first suite uses a temporary database, tests contract behaviour and checks 50 real loopback sockets across three deliveries. The cluster test uses two processes and restarts one. Both default to SQLite. For MongoDB testing set `TEST_MONGODB_URI` in the shell to a disposable replica set that permits creating uniquely named test databases. These scripts ignore the app's MongoDB URI and model keys. The optional `--redis` check requires a live broker. The failover test requires Docker and uses a separate temporary Redis container, two local workers and 50 clients. It stops that test broker and restores it while checking sequence and latency on every socket. The optional Chromium test covers screen widths, signup, prediction, chat, questions and offline reload. It saves screenshots under data.

## Submit a live link

1. Deploy the included Dockerfile as an always-on web service. A single instance is enough for the basic contract. Keep the server running between requests so the simulator continues ticking.
2. Set the host's `MONGODB_URI` secret and `MONGODB_DB` to use Atlas. For SQLite only, mount writable persistent storage at `/data` for the container's `fan` user and set `DATABASE=/data/match.sqlite`. The server uses the hosting environment's `PORT` or 8000. Configure HTTPS and forward WebSocket upgrades for `/ws`. Serve the UI and API at the same origin.
3. Set `GEMINI_API_KEY` as a server-side secret or configure another provider as described above. Check the provider quota and run the AI check inside the service. Try a real chat and a question. Verify the subsequent commentary event on a live WebSocket.
4. Set the host's readiness path to `/api/ready`, then run `python -m tests.load_test https://your-host` from a machine with a synchronized clock. This checks health, readiness, cadence, 50 connections and replay. Test a page reload offline and reconnect. Restart the service and confirm that the next sequence number increases and an existing account still works.
5. For multiple instances point all workers at the same MongoDB and Redis services. SQLite workers need a shared local disk on a single host.

See [the walkthrough](docs/WALKTHROUGH.md) for the contract, tradeoffs and review questions.

# Krikbuzz Live

A simulated India vs Australia T20 with a live scoreboard, predictions, fan chat and a match assistant. The browser, REST API and WebSocket share one origin. Python 3.12, aiohttp, SQLite WAL and vanilla JavaScript. No frontend build step.

## Run locally

On Windows with Python 3.12, extract the folder and run `start.bat`. Or run these commands from the project directory in PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python server.py
```

On Linux or macOS use `python3.12 -m venv .venv`, `source .venv/bin/activate`, `python -m pip install -r requirements.txt` and `python server.py`. Open http://localhost:8000. Keep the process running. The simulator starts automatically and resumes from the latest saved delivery. Use the environment's Python for every command below.

Anyone can view scores and ask questions. Use Sign in → Create account for chat and predictions. Passwords need eight characters. Sign up your own account first, then use `python manage.py --admin your-email@example.com` locally to promote it. Use `--fan` to revert. There is no default admin password. The server reads the role on each request.

## Enable external services

Copy `.env.example` to `.env` and restart the server after changes. Never commit credentials, private keys or the match database.

* For model-backed features, set LLM_API_KEY, LLM_URL and a model available to your provider. The URL must accept OpenAI-compatible chat completions. Budget for about 34,000 commentary requests per day plus summaries, chat and questions. The sample model name is configurable. With no key the app uses local commentary, keyword matching and basic abuse filtering. This fallback alone does not meet the live AI rubric. A configured but failing model blocks uncertain chat and uses safe fallbacks elsewhere. Test a normal chat, an insult and an unsupported question before going live. The model receives delivery facts, questions and chat text. Do not enter private information.
* For wicket alerts run `python manage.py --push-keys` once. Copy its two output lines into .env and set VAPID_CONTACT to mailto: followed by a real contact email. Restart, sign in and tap the bell to subscribe. Use localhost or HTTPS. Tap again to unsubscribe. Voice questions need a compatible browser, microphone permission and sometimes network access for speech recognition.
* For two workers on one Docker host, use `docker compose up --build`. Open localhost ports 8000 and 8001. Both mount the same local volume. Redis wakes subscribers, and polling reads missed events during an outage. For push in containers mount the same private key read-only on both and pass all VAPID variables. Use `docker compose exec first python manage.py --admin your-email@example.com` for roles in this database.

## Verify

```sh
python -m unittest -v
python cluster_test.py
python -m pip install playwright
python -m playwright install chromium
python browser_test.py
```

The first suite uses a temporary database, tests contract behaviour and checks 50 real loopback sockets across three deliveries. The cluster test uses two processes and restarts one. Export REDIS_URL in the shell to exercise Redis there. The optional Chromium test covers screen widths, signup, prediction, chat, questions and offline reload. It saves screenshots under data. All tests use isolated match data.

Local checks passed for six unit and contract tests and two processes with the database fallback. The browser binary, Docker, Redis, provider credentials and Web Push service were unavailable during packaging. Validate those integrations separately. Repeat the latency check on the eventual live URL.

See WALKTHROUGH.md for the contract, tradeoffs and review questions.

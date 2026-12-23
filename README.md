# Krikbuzz Live

A simulated India vs Australia T20 with a live scoreboard, predictions, fan chat and a match assistant. The browser, REST API and WebSocket share one origin. Python 3.12, aiohttp, SQLite WAL and vanilla JavaScript. No frontend build step.

## Try the match centre

* **Commentary** shows the current pair, last bowler and every delivery in the game. Filter for boundaries, wickets or extras.
* **Scorecard** shows both innings once the chase starts, including dismissals, bowling economy and fall of wickets. **Overs** charts the runs in each over. **Highlights** shows the most recently completed innings.
* **Predict** before the next over starts. Check **Leaderboard** for all-time points and your last five picks. One exact prediction earns 10 points, an adjacent bucket earns 3.
* **Ask the match** accepts questions such as “Who is on strike?”, “How many runs in this over?” and, during the chase, “What is the required run rate?” Try “Who will win?” to see a refusal.

## Run locally

On Windows with Python 3.12, extract the folder and run `start.bat`. Or run these commands from the project directory in PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python server.py
```

On Linux or macOS use `python3.12 -m venv .venv`, `source .venv/bin/activate`, `python -m pip install -r requirements.txt` and `python server.py`. Open http://localhost:8000. Keep the process running. The simulator starts automatically and resumes from the latest saved delivery. Use the environment's Python for every command below.

Anyone can view scores and ask questions. Use Sign in → Create account for chat and predictions. Passwords need eight characters. Sign up your own account first, then use `python manage.py --admin your-email@example.com` locally to promote it. Use `--fan` to revert. There is no default admin password. The server reads the role on each request. Sign out and back in to refresh the account menu after promotion. Click your name to simulate one extra ball.

## Enable external services

Copy `.env.example` to `.env` and restart the server after changes. Never commit credentials, private keys or the match database.

Run `python manage.py --check-ai` to send one sample classification to the configured provider. This check bypasses local fallbacks. Without VAPID keys the bell offers browser notifications only while the page stays open.

* For model-backed features, set LLM_API_KEY, LLM_URL and a model available to your provider. The URL must accept OpenAI-compatible chat completions. Budget for about 34,000 commentary requests per day plus summaries, chat and questions. The sample model name is configurable. With no key the app uses local commentary, keyword matching and basic abuse filtering. This fallback alone does not meet the live AI rubric. A configured but failing model blocks uncertain chat and uses safe fallbacks elsewhere. Test a normal chat, an insult and an unsupported question before going live. The model receives delivery facts, questions and chat text. Do not enter private information.
* For wicket alerts run `python manage.py --push-keys` once. Copy its two output lines into .env and set VAPID_CONTACT to mailto: followed by a real contact email. Restart, sign in and tap the bell to subscribe. Use localhost or HTTPS. Tap again to unsubscribe. Voice questions need a compatible browser, microphone permission and sometimes network access for speech recognition.
* For two workers on one Docker host, use `docker compose up --build`. Open localhost ports 8000 and 8001. Both mount the same local volume. Redis wakes subscribers, and polling reads missed events during an outage. For push in containers mount the same private key read-only on both and pass all VAPID variables. Use `docker compose exec first python manage.py --admin your-email@example.com` for roles in this database.

## Verify

```sh
python -m unittest -v
node --test score.test.js
python cluster_test.py
python -m pip install playwright
python -m playwright install chromium
python browser_test.py
```

The first suite uses a temporary database, tests contract behaviour and checks 50 real loopback sockets across three deliveries. The cluster test uses two processes and restarts one. Export REDIS_URL in the shell to exercise Redis there. The optional Chromium test covers screen widths, signup, prediction, chat, questions and offline reload. It saves screenshots under data. All tests use isolated match data.

## Submit a live link

1. Deploy the included Dockerfile as an always-on web service. A single instance is enough for the basic contract. Keep the server running between requests so the simulator continues ticking.
2. Mount writable persistent storage at `/data` for the container's `fan` user and set `DATABASE=/data/match.sqlite`. The server uses the hosting environment's `PORT` or 8000. Configure HTTPS and forward WebSocket upgrades for `/ws`. Serve the UI and API at the same origin.
3. Set `LLM_API_KEY`, `LLM_URL` and `LLM_MODEL` as server-side secrets or environment variables. Check the provider quota and run the AI check inside the service. Try a real chat and a question. Verify the subsequent commentary event on a live WebSocket.
4. Check `/api/health`, then run `python load_test.py https://your-host` from a machine with a synchronized clock. This opens 50 connections to your own deployment. Test a page reload offline and reconnect. Restart the service and confirm that the next sequence number increases and an existing account still works.
5. For the optional Redis setup use Compose and one host with a shared local disk. Separate machines with separate SQLite files will have independent matches even if they share Redis.

See WALKTHROUGH.md for the contract, tradeoffs and review questions.

# Krikbuzz Live architecture

The browser follows a single simulated match named `demo`. A game has two innings. The simulator starts the next game without resetting the delivery sequence.

## Components

```mermaid
flowchart TD
    Browser[Mobile or desktop browser] <-->|HTTPS and WebSocket| API[aiohttp web service]
    Browser <-->|Offline assets| SW[Service worker]
    Browser <-->|Saved scorecard| Local[Browser storage]
    API --> Simulator[Simulator and cricket rules]
    Simulator -->|Atomic delivery and events| DB[(MongoDB Atlas or local SQLite)]
    API <-->|Auth, predictions, chat and snapshots| DB
    DB -->|Committed events| Hub[WebSocket hub per worker]
    Hub -->|Ordered messages| Browser
    Hub <-->|Worker wake-ups| Redis[Redis Pub/Sub]
    API <-->|Constrained requests| AI[Gemini]
    API -->|Wicket alerts| Push[Web Push]
    Push --> SW
```

The [Render Blueprint](render.yaml) runs a Docker web service and a private Redis-compatible service. The [Compose setup](compose.yaml) exercises two web workers. The frontend, API and WebSocket share an origin.

## Data model

| Record | Identity and use |
| --- | --- |
| Users and sessions | Unique email, salted scrypt password hash and server-owned role. A hashed bearer token maps to a user and expiry. |
| Match state | Atlas stores the latest delivery and counters in the demo state document. SQLite reads the latest ball and event IDs. |
| Balls | Increasing integer sequence, timestamp, game, innings, over, legal-ball flag, outcome, batter, bowler, commentary and score snapshot. |
| Events | A separate integer cursor orders ball, chat, commentary, summary and leaderboard messages. Retention is bounded. Durable ball history supports longer replays. |
| Predictions | Unique user, game, innings and over. Each record stores a bucket and points after settlement. The leaderboard aggregates settled picks. |
| Chat | Message ID, user, display name, text and timestamp. The sliding window counts five attempts per user in ten seconds. |
| Highlights and subscriptions | Each game and innings has a three-item recap. A browser push endpoint identifies its subscription and delivery keys. |

## From delivery to screen

1. [Scoring](backend/cricket.py) advances legal balls, rotates strike and tracks the next prediction target. A wide or no-ball adds an extra without advancing legal-ball count. The first delivery locks that over even if it is an extra.
2. [MongoDB](backend/mongo_store.py) uses a transaction against the shared state document. [SQLite](backend/storage.py) serializes writes with an immediate transaction. The same commit records the ball, emits events and settles a closed over for 10, 3 or 0 points.
3. After the Atlas transaction commits, [the server](backend/server.py) can immediately enqueue the exact events it wrote if their IDs follow its local cursor. A gap triggers an ordered database read. If a concurrent poll returns the same events, the cursor suppresses duplicates. Peer workers receive a [Redis](backend/redis_hub.py) signal and read committed events in order. Periodic polling covers missed signals. Commentary and push delivery run asynchronously.
4. A reconnecting browser sends its last sequence. The server registers the socket queue before reading the database boundary, replays stored balls through that boundary, fills non-ball events since the snapshot and then sends newer queued events. A gap or overflowing queue forces a reconnect. The client ignores duplicates.

## Model boundaries

[The match assistant](backend/intelligence.py) matches supported questions against known intents. Model output can select a label, never a numerical answer. Python formats figures from the stored snapshot. Commentary placeholders are bound to the delivery and recap text comes from computed facts. During provider failures the app can show local facts. With a configured but unavailable moderator, uncertain chat receives HTTP 503 and the client preserves its draft. Rejected abuse receives 422.

## Trade-offs

* A single ordered event log simplifies replay. The shared state document, leaderboard aggregation and per-socket writes can limit throughput at 100,000 viewers. Measure queue depth, commit time and delivery latency before adding gateways and incremental standings.
* A persisted delivery can be replayed immediately after a disconnect. Waiting for the transaction and reading events adds database round trips. Measure the app-to-Atlas network path as well as client latency.
* Cached templates reduce model calls. Per-ball mode needs a higher request budget. The free hosting plan can pause simulation during inactivity.
* The service worker caches public assets. The browser saves the latest game for offline reading. Live actions resume after reconnection.

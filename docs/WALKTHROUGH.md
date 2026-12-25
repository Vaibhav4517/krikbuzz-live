# Krikbuzz Live walkthrough

## Trace a delivery in the code

1. In backend/server.py the simulator schedules the next delivery from the previous timestamp. backend/database.py selects backend/mongo_store.py when MONGODB_URI is configured, otherwise backend/storage.py handles SQLite. In MongoDB each tick reads and updates the demo state within a transaction. Two simultaneous writers conflict on that document. The driver retries a conflicting transaction and checks the clock again. An admin can force one extra delivery.
2. In backend/cricket.py, deliver updates the batting pair, runs, wickets, extras and legal ball count. Example: a wide at 4.5 adds one run, leaves the score at 4.5 and locks the same over. The next legal ball brings it to 5.0. Run rate is six times runs divided by legal balls, or zero before the first legal ball. This simulator models bowled wickets, one-run wides and no-balls, free hits and bat runs. It omits byes, run-outs, rain rules and super overs.
3. One transaction saves the delivery, its complete score snapshot, an ordered event and any prediction results. At 120 legal balls, ten wickets or a successful chase, close the innings. The next delivery starts a new innings or a new game. Sequence numbers keep increasing across resets.
4. backend/server.py wakes the hub and starts asynchronous commentary and notification tasks. Each fan has a separate outbound queue. frontend/app.js checks sequence continuity, updates the score and saves the latest ball locally.
5. The snapshot includes 36 recent deliveries and compact records for the rest of this game. frontend/score.js reads these in chronological order. It groups the runs and legal balls by bowler, counts boundaries, and resets the partnership after each wicket. frontend/app.js caches the last full score and the compact game history. The service worker caches the app shell. First visit requires a network connection.

## Contract and acceptance checks

| Requirement | Request or check | Expected behaviour |
|---|---|---|
| Health | GET /api/health | JSON status ok |
| M1 | POST /api/auth/signup with email, password, name. POST /api/auth/login with email, password | token and user. Only the local role tool can grant admin. Scrypt plus per-user salts, hashed random session tokens, seven-day expiration. Use Authorization header with Bearer and the token. |
| M1 | POST /api/matches/demo/simulate | 401 for guests, 403 for fans, one immediate delivery for admins |
| M2 | GET /api/matches and GET /api/matches/demo/balls?since=5 | matches array with score and next prediction window. balls array starts at seq 6 when available. |
| M3 | /ws?matchId=demo&since=5 | Replay in increasing sequence followed by live events. Filter on type ball. Also receives chat, commentary, summary and leaderboard events. |
| M4 | POST /api/matches/demo/predictions with innings, over, bucket and optional game | Send the next object from matches plus bucket 0-5, 6-10 or 11+. Innings and overs start at one. Duplicate or locked picks return 409. |
| M4 | GET /api/matches/demo/leaderboard | Top 100 by cumulative points across demo games. Correct bucket earns 10, adjacent earns 3, other earns 0. Completed partial overs count. Picks for an over that never starts remain unscored. |
| M5 | POST /api/matches/demo/chat with text | Auth required. Sliding window of five attempts per account in ten seconds, including rejected messages. Sixth returns 429. Abuse returns 422. |
| M6 | POST /api/matches/demo/ask with question | Returns answer and snapshot sequence. Try “Who is the top scorer?” and “What is tomorrow’s weather?” |
| M7 | Resize, disconnect, refresh, tab through controls | Check scorecard, accessible labels, focus, status and recovery. Browser test supplied. |
| G1 | Run `python -m tests.cluster_test --redis` | Both workers receive peer notifications, share chat and replay after a worker restart. |
| G2 | Wait for end of innings | The model selects and orders three verified highlights when enabled |
| Wicket alerts | Sign in, enable the bell and close the match tab | With VAPID configured and notifications allowed, a wicket shows the score and dismissal. Tap the alert to return to the match. |
| Offline PWA | Open Scorecard, wait for the saved indicator, disconnect and reload | The scorecard and overs remain visible with a timestamp. Reconnect to resume live updates. |
| Voice | Tap the mic in Ask the match and ask “Who is on strike?” | The final transcript is sent to the grounded Q&A endpoint. Cancel by tapping the mic again. |

## Review questions

**How does Redis connect two instances?**

After the database commits a change, `backend/server.py` calls `hub.signal()`. That wakes the local fan-out loop and schedules a message on the shared Redis channel. The message contains only a random worker ID. In `backend/redis_hub.py` every other subscriber wakes its own loop and fetches committed events after its last event ID. Multiple writes can share one notification. A worker ignores its own messages.

Run `python -m tests.redis_failover` to show why the database log matters. Redis Pub/Sub doesn't store missed notifications. Each worker checks the log every 500 ms even when subscribed and every 200 ms while disconnected. On reconnect the subscription acknowledgement triggers an immediate read. The test verifies that 25 clients per worker continue receiving consecutive balls through a broker outage and recovery. The database must stay reachable throughout.

**How do you prevent missed balls during reconnect?**

Suppose the fan has 40 and the latest delivery is 44. The server registers a queue before reading the current ball number and event ID together from the demo state. A single writer replays balls 41 through 44 from storage. Delivery 45 waits in the queue. After replay, the writer skips queued events at or below the captured event ID and sends newer ones. Separate sequence and event IDs matter because a chat also advances the event log. The client ignores duplicate deliveries and reconnects on a gap. A slow consumer filling 256 slots is disconnected so other fans can continue. MongoDB expires short-lived events after an hour but retains the balls for future replay.

**How does Atlas prevent double predictions?**

The prediction transaction checks the expected game, innings and over and updates the same state document that the simulator updates. If a delivery races the prediction, a retry checks the new target. A unique index on fan ID, game, innings and over rejects duplicates. The closing ball, points and leaderboard event commit together. PyMongo calls run in worker threads so a database round trip lets the event loop keep serving other sockets.

During a reconnect the client displays the refreshed snapshot but keeps its previous socket cursor. It checks the replay one sequence at a time without rolling the displayed score backwards. On a fresh page load the snapshot supplies the starting cursor. The optional eventId from that snapshot lets the server queue chat and standings changes during the HTTP-to-WebSocket handoff, within the retained event history.

**How does the AI stay grounded?**

The server reads a stored snapshot. A full-question pattern must match a supported request. A valid model label must agree with the matched intent. If the provider fails or sends an invalid label, the matched local intent supplies the fallback. Python formats every numerical answer. The top scorer is the current innings leader, with ties resolved by batting order. Unusual wording may be refused. Commentary starts with a factual line and accepts a generated replacement only if the batter, bowler and play placeholders pass a restricted grammar. The model can select three ordered highlights from facts computed locally.

**What happens when Gemini is rate limited?**

In `backend/model_client.py` each worker shares a session, a rolling request budget and a cooldown across AI features. Simultaneous identical requests share one result. The model chooses reusable wording for a delivery type, and the server fills the placeholders from the current delivery. This avoids requesting the same wording every few seconds. After a quota error the worker honors any longer retry hint, then allows one probe. Scoring and replay continue independently. Unverified chat stays out of the public feed and the user can retry the saved draft. The model tests use a local HTTP server and a controlled clock to reproduce quota errors, timeouts and recovery.

**What breaks at 100,000 fans?**

Measure socket memory, file descriptors, event loop delay, egress and queue depth. Each score snapshot includes player data. At 3 KB per ball and 100,000 fans every 2.5 seconds, outbound traffic alone is around 120 MB/s before framing. The per-process socket loop, contention on one MongoDB state document and recalculating the leaderboard at every over are likely bottlenecks. Run load-balanced WebSocket gateways, cache common snapshots, broadcast compact deltas, partition writes by match and maintain incremental standings. Use a fenced simulator leader and distribute events via a durable stream. Separate push jobs and AI quotas from scoring. Retain replay and measure p95 and p99 at the client.

**How would you verify the submission?**

Run python -m tests.load_test against localhost or pass the deployed HTTPS origin as its argument. It checks 50 clients over five live balls. Synchronize clocks first. Compare worst end-to-end time with arrival spread. An under-one-second local test does not guarantee hosted performance. Before hosting add TLS, WebSocket upgrade forwarding, disk monitoring, backups, API cost limits and abuse controls at the edge. Keep the simulator on an always-running process. Full ball snapshots accumulate at roughly 35,000 rows per day, so check actual database growth.

**How did AI help?**

Describe the actual assistance you used, including code generation, artwork, tests and review. Rehearse by tracing a real delivery, explaining a failed prediction and changing one rule with a test. Distinguish work you reviewed yourself from generated material and report only checks you ran.

## Three-line project description

Krikbuzz Live simulates an India–Australia T20 and broadcasts every stored delivery over WebSockets.  
Fans predict overs, follow live rankings and chat while a match assistant answers scorecard questions.  
A cached scorecard, voice input and optional wicket alerts help fans follow the match on mobile.

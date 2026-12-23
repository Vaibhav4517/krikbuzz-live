# Krikbuzz Live walkthrough

## Trace a delivery in the code

1. In server.py, simulator wakes every 150 ms. In storage.py, tick takes a short SQLite write lock and checks whether 2.45 seconds have elapsed. A second process sees the committed timestamp and skips the duplicate tick. An admin can force one additional delivery.
2. In cricket.py, deliver updates the batting pair, runs, wickets, extras and legal ball count. Example: a wide at 4.5 adds one run, leaves the score at 4.5 and locks the same over. The next legal ball brings it to 5.0. Run rate is six times runs divided by legal balls, or zero before the first legal ball. This simulator models bowled wickets, one-run wides and no-balls, free hits and bat runs. It omits byes, run-outs, rain rules and super overs.
3. One transaction saves the delivery, its complete score snapshot, an ordered event and any prediction results. At 120 legal balls, ten wickets or a successful chase, close the innings. The next delivery starts a new innings or a new game. Sequence numbers keep increasing across resets.
4. server.py wakes the hub and starts asynchronous commentary and notification tasks. Each fan has a separate outbound queue. public/app.js checks sequence continuity, updates the score and saves the latest ball locally.
5. The snapshot includes 36 recent deliveries and compact records for the rest of this game. public/score.js reads these in chronological order. It groups the runs and legal balls by bowler, counts boundaries, and resets the partnership after each wicket. public/app.js caches the last full score and the compact game history. The service worker caches the app shell. First visit requires a network connection.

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
| G1 | Open two Compose ports | Same sequence and chat on both. Redis signals both workers. |
| G2 | Wait for end of innings | The model selects and orders three verified highlights when enabled |
| Bonus | Subscribe via bell, load offline and use microphone | Requires browser permissions and VAPID for push. Voice depends on browser support. |

## Review questions

**How do you prevent missed balls during reconnect?**

Suppose the fan has 40 and the latest delivery is 44. The server captures 44 and an event log watermark under one transaction, registers the queue, then sends 41 through 44 from the balls table. A new delivery 45 waits in that queue. A single writer drains it after replay. Separate sequence and event IDs matter because a chat also advances the event log. The client ignores duplicates and reconnects on a gap. If a slow consumer fills 256 slots, it is disconnected so other fans can continue. Only ball replay is guaranteed. The snapshot refreshes recent chat and standings.

During a reconnect the client displays the refreshed snapshot but keeps its previous socket cursor. It checks the replay one sequence at a time without rolling the displayed score backwards. On a fresh page load the snapshot supplies the starting cursor. The optional eventId from that snapshot lets the server queue chat and standings changes during the HTTP-to-WebSocket handoff, within the retained event history.

**How does the AI stay grounded?**

The server reads a stored snapshot. A full-question pattern must match a supported request. A valid model label must agree with the matched intent. If the provider fails or sends an invalid label, the matched local intent supplies the fallback. Python formats every numerical answer. The top scorer is the current innings leader, with ties resolved by batting order. Unusual wording may be refused. Commentary starts with a factual line and accepts a generated replacement only if the batter, bowler and play placeholders pass a restricted grammar. The model can select three ordered highlights from facts computed locally. Moderation applies a basic local screen before invoking the model. A provider failure with a configured key blocks uncertain messages.

**What breaks at 100,000 fans?**

Measure socket memory, file descriptors, event loop delay, egress and queue depth. Each score snapshot includes player data. At 3 KB per ball and 100,000 fans every 2.5 seconds, outbound traffic alone is around 120 MB/s before framing. A per-process loop over every socket and a single SQLite writer limit this design. Run load-balanced WebSocket gateways, broadcast compact deltas, shard by match, move the durable log and predictions to partitioned Postgres, use a fenced simulator leader and distribute events via a durable stream. Separate push jobs and AI quotas from scoring. Retain replay and measure p95 and p99 at the client. This build targets two workers on one host with a local volume. Do not share SQLite WAL over a network filesystem.

**How would you verify the submission?**

Run python load_test.py against localhost or pass the deployed HTTPS origin as its argument. It checks 50 clients over five live balls. Synchronize clocks first. Compare worst end-to-end time with arrival spread. An under-one-second local test does not guarantee hosted performance. Before hosting add TLS, WebSocket upgrade forwarding, disk monitoring, backups, API cost limits and abuse controls at the edge. Keep the simulator on an always-running process. Full ball snapshots accumulate at roughly 35,000 rows per day, so check actual database growth.

**How did AI help?**

Describe the actual assistance you used, including code generation, artwork, tests and review. Rehearse by tracing a real delivery, explaining a failed prediction and changing one rule with a test. Distinguish work you reviewed yourself from generated material and report only checks you ran.

## Three-line project description

Krikbuzz Live simulates an India–Australia T20 and broadcasts every stored delivery over WebSockets.  
Fans predict overs, follow live rankings and chat while a match assistant answers scorecard questions.  
A cached scorecard, voice input and optional wicket alerts help fans follow the match on mobile.

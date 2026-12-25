# Deploy Krikbuzz Live

## Render

1. Open [Deploy to Render](https://render.com/deploy?repo=https://github.com/Vaibhav4517/krikbuzz-live), sign in and grant access to this repository. The root `render.yaml` selects a Docker web service and private Render Key Value instance in Singapore, both on the free plan. The services share an internal Redis connection.
2. In the Render setup form, set `MONGODB_URI`, `GEMINI_API_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_CONTACT`. Use the inline VAPID values from your private environment. Review the plans and apply the Blueprint. Render sets `PORT` automatically.
3. As soon as the web service appears, select **Connect → Outbound** on that service. Add each displayed [outbound range](https://render.com/docs/outbound-ip-addresses) to the [Atlas project IP access list](https://www.mongodb.com/docs/atlas/security/ip-access-list/). These ranges can be shared with other services, so use a dedicated database user scoped to the application database.
4. If the first build finished before Atlas was reachable, choose **Manual Deploy → Deploy latest commit**. Use this action for subsequent releases too. Automatic deployments are off.
5. Once healthy, use the actual service URL shown in Render for the acceptance checks below. [Free web services](https://render.com/docs/free) can sleep after 15 minutes without inbound traffic. For uninterrupted simulation, select an always-on paid plan before judging. Free services also lose local files across restarts. Keep Atlas enabled.

## Other Docker hosts

Use one always-on Docker web service for the first deployment. Build the root Dockerfile with the repository root as context. The container listens on the host's `PORT`, defaulting to 8000. Serve the frontend and API on the same HTTPS origin. Forward WebSocket upgrades on `/ws`. Keep the simulator running even when no fans are connected.

## Before starting

Keep secrets in the host's environment settings. Rotate any credentials previously shared in chat. Never include a real `.env` in a repository, image or upload.

| Setting | What to configure |
| --- | --- |
| `MONGODB_URI`, `MONGODB_DB` | Supply the Atlas connection string and database name. Give the database user read/write access and allow the deployment host's outbound IP in Atlas. Run `python -m backend.manage --check-db` from the deployed container. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Supply the key and a model available to your project. Run `python -m backend.manage --check-ai` for one real classification request. |
| `AI_COMMENTARY_MODE`, `AI_REQUESTS_PER_MINUTE` | The defaults are `cached` and `5`. To request an individual AI line for each ball, choose `per_ball` and set a budget supported by the provider. At 2.35 seconds per ball, plan for up to 26 commentary requests per minute, plus chat, questions and summaries. Allow for daily quotas too. |
| `REDIS_URL`, `REDIS_CHANNEL` | Leave the URL empty for one worker using database polling. For two workers, share the same Atlas database, Redis broker and channel. Run `python -m backend.manage --check-redis` on each. Localhost in a hosted container refers to that container. |
| `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_CONTACT` | Set all three for background wicket alerts. Reuse one key pair across restarts and workers. See the [setup instructions](../README.md#bonus-features). |

To use SQLite on a single host, leave `MONGODB_URI` empty and mount a persistent volume at `/data` writable by the container user `fan`. Set `DATABASE=/data/match.sqlite`. This starts a separate database. It does not import accounts, scores or predictions from Atlas. A restart alone cannot test volume persistence. Recreate the container with the same volume and verify the account and score still exist.

## Health and acceptance

1. Set the platform health check to `/api/ready`. It returns 503 if storage cannot respond within two seconds, either live task stops or the latest ball is more than nine seconds old. This tolerance is for restarts. The competition still requires a ball every three seconds. The contract path `/api/health` returns the required status independently.
2. Open `/api/matches/demo/realtime`. Confirm the transport and AI state. A cooldown means the provider or the local budget is limiting requests. Readiness does not test model output or notification delivery.
3. From a machine with a synchronized clock and the backend dependencies installed, run `python -m tests.load_test https://your-host` against your own service. This opens 50 WebSockets, checks five deliveries, matches HTTP history against replay and waits for the following ball. It creates no accounts or chat messages.
4. Register a fan, predict the next over, check the leaderboard after it ends, send chat, and ask who is on strike. Check three highlights at the innings change. For admin access, promote an existing account from the server using `python -m backend.manage --admin your-email@example.com`, then sign in again.
5. On a phone, allow notifications and microphone access. Check an alert with the match tab closed, ask a voice question, and reload the saved scorecard offline. Reconnect and confirm live updates resume.

If Atlas fails during the TLS handshake, check the cluster status, outbound network rules and the [Atlas IP access list](https://www.mongodb.com/docs/atlas/troubleshoot-connection/). Run the check from the actual hosting environment. The app never redirects failed Atlas writes to SQLite.

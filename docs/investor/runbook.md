# Investor demo runbook

## 1. Set up (once)

```bash
make setup            # dependencies, Postgres + Mailpit (Homebrew), databases, migrations, Chromium
```

## 2. Reset to the known demo state (before every demo)

```bash
make reset-demo       # DESTROYS local dev data, then seeds the two synthetic businesses
```

Then start, each in its own terminal:

```bash
make dev-api          # API on :8000
make dev-web          # web on :3000
make dev-livekit      # meeting server on :7880
make dev-host         # AI demo host worker
make dev-sample       # sample product the AI host demonstrates, :8300
make worker           # background jobs (agent runs, knowledge)
```

Open **Status** in the app: every service in "Demo environment right now" should say *running*.

## 3. Pre-demo checklist (spec "Investor demo checklist")

- [ ] `make investor-run` passed 3 of 3 on this commit (`docs/investor/evidence/run-summary.md`).
- [ ] `make test` and `make e2e` pass; note the commit SHA.
- [ ] Spending: no paid provider is configured (`.env` has no provider keys); every capability on
      **Status** is LOCAL_REAL, SIMULATED or PLANNED — none is LIVE_PRODUCTION.
- [ ] Remote guest path tested, if used (section 4).
- [ ] Roles: an owner, an observer (`?role=observer`) and an attendee each tried once.
- [ ] AI notice shown on the join page and in the room.
- [ ] No real campaigns or production credentials anywhere; Mailpit catches all email.
- [ ] Fallback ready: the latest `docs/investor/evidence/investor-run.webm` and this runbook.

## 4. A guest on another device

What the guest needs to reach: the **web app** (it proxies the API, so one address is enough) and the
**LiveKit server** (signalling on 7880 plus media).

| Where the guest is | Setup | Verified in this sprint |
|---|---|---|
| Same computer, second browser | Nothing extra | Yes — every investor run does this |
| Same Wi-Fi | `LIVEKIT_BIND=0.0.0.0 make dev-livekit`; in `.env` set `LIVEKIT_URL=ws://<this-mac-ip>:7880`; run the web with `make dev-web` and share `http://<this-mac-ip>:3000`. Dev keys: only on a network you trust. | No (documented from P9) |
| Another network (internet) | Expose the web app over HTTPS (any HTTPS tunnel to port 3000) **and** make LiveKit reachable: either a host with public TCP 7880/7881 and UDP 50000–60000, or LiveKit Cloud by setting `LIVEKIT_URL`, `LIVEKIT_API_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` (a provider account — needs the founder's approval under the ₹0 spending policy). A web-only tunnel is not enough for the live room: guests then see the static presentation and AI notice without the meeting. | No |

Test the chosen path from the actual guest device before the meeting.

## 5. Failure fallback (spec "Failure fallback")

- Remote room fails → run the demo locally on this computer (second browser) and show
  `investor-run.webm` and `run-summary.md` as recorded evidence. Say that remote access needs the
  local host, tunnel and media transport running.
- Never claim a session completed if it did not: open the session page, show its status and events,
  and reschedule.
- A service is down → **Status** shows which; restart it from section 2.

## 6. Recording the demo video

`make investor-run` records the investor E2E (the owner's screen) to
`docs/investor/evidence/investor-run.webm`; the guest's screen is recorded beside it under
`apps/web/test-results/`. A narrated walkthrough is for the founder to record
using `script.md`.

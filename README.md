# Maccabi Health MCP (local)

Local [MCP](https://modelcontextprotocol.io) server giving an AI assistant
access to **your own** Maccabi (מכבי שירותי בריאות) health data, by replaying the
same API calls the Maccabi iOS app makes. It reads your profile, messages,
medical summary, past approvals, and can search / book / cancel appointments.

> **Unofficial & personal.** Not affiliated with or endorsed by Maccabi. It is a
> client for *your own* account only, like logging in with the app. There is no
> official API; endpoints were learned by observing the app's own traffic and may
> change or break at any time. Use at your own risk.

## Security — read first

This server authenticates as you, so its credential files are **secrets** and are
git-ignored; never commit them:

- `token.json` — your biometric login token (a live credential to your health
  record) + your member id.
- `config.json` — your member id and static request headers.

Keep them `chmod 600`. `config.example.json` / `token.example.json` show the shape.

## Setup

```bash
python3 -m venv venv && ./venv/bin/pip install "mcp<2" httpx
# Bootstrap once: capture a Maccabi app login through an intercepting proxy
# (e.g. mitmproxy) to get a biometric token, then:
./venv/bin/python bootstrap.py          # writes token.json + config.json
# Register with Claude Code:
claude mcp add maccabi -s user -- /path/to/maccabi-mcp/run.sh
```

## How it authenticates

Maccabi sits behind an F5 APM gateway (very short session, ~3–5 min) plus an
app token (`MATHKEN`). The app's Face-ID login is just a stored **biometric
token** replayed to the server. This project does the same thing autonomously:

```
biometric token ──> GET  mac.maccabi4u.co.il/biometric/login?token=…   (SAML)
                ──> POST m.mhealth.co.il/saml/sp/profile/post/acs       (F5 session cookies)
                ──> GET  m.mhealth.co.il/xonc/infosec/token             (MATHKEN)
                ──> GET  …/ExternalToken/Biometric/…                    (next biometric token)
```

The biometric token is **reusable and self-rotating**, so the server logs in on
its own, with no proxy and no phone. It does not conflict with the real app.

- `maccabi_auth.py` — the login chain above.
- `server.py` — MCP tools; caches the session, re-logs-in on expiry, rotates the token.
- `token.json` (chmod 600) — the stored biometric token + member id. **Secret.**
- `config.json` — member id + static `MAC-*` header template.

## Auth modes

- **biometric (backup, active now)** — stored rotating token. Autonomous.
- **sms (primary, planned)** — per-use SMS re-auth, so access is temporary and
  needs your phone each time. Pending a capture of the SMS-login flow.

## Tools

Read (autonomous, read-only):
`profile`, `approvals`, `messages`, `medical_summary`, `unread_count`,
`medical_file`, `all_actions`, `provider_details`, `future_appointments`
(204 when none), `notifications`, `tasks`, `visit_summary`, `inquiry_details`,
`document`, `raw`, `auth_status`.

- `notifications` — update center (new doctor messages, reminders).
- `tasks` — home action items (prescriptions to buy, referrals to handle).
- `visit_summary(visit_id)` — one past visit's summary + its PDF link.
- `inquiry_details(inquiry_id)` — a doctor request/inquiry + its form PDF links.
- `document(path)` — fetch a stored PDF (base64) by an encrypted link token from
  `visit_summary` (`visit_summary_pdf_link`) or `inquiry_details` (`link_pdf`).
  visit_id / inquiry_id come from the app's CouchBase timeline or a notification.

Appointments (full lifecycle, verified end-to-end — real booking confirmed):
- Find a **specialist** by specialty + location:
  `search_specialists` → `search_slots` → `book_appointment` → `cancel_appointment`.
- Book with an **ascribed** doctor:
  `my_doctors` → `visit_types` → `search_slots` → `book_appointment`.

`search_specialists(specialty, lat, lon)` wraps Maccabi's `serguide` doctor search
(authenticates with the F5 session cookies, not MATHKEN). It takes a Hebrew
specialty name (e.g. `"עיניים"`) or a 3-digit field code, defaults the location to
the center/Shfela belt, and returns each doctor's nearest appointment plus the
`object_id`/`employee_id` that `search_slots`/`book_appointment` need. Known
specialty→code mappings live in `SPECIALTY_CODES` in `server.py` (extend as
discovered; the search response echoes the resolved name, confirming a code).
`summons_type` `"3"` = direct booking; `"8"` = usually needs a referral/phone
(`search_slots` returns nothing for those).

`book_appointment` and `cancel_appointment` take `confirm=True`; with
`confirm=False` they only echo the details and do nothing, so the caller must
show the user the exact doctor/date/time and get a yes before confirming.

Partial / known limits:
- `visits` — endpoint wired, but returns empty on cold replay; the real data
  arrives through the app's CouchBase timeline sync, not a plain GET.
- Lab results — the single-file fetch (`get_test_result_file`) is known, but the
  results *list* endpoint was not captured, so there's no tool yet.

Not built — each needs one more proxy capture of that exact flow:
- **Lab-results list.**
- **SMS login** (planned primary auth): captured (ID + OTP, no password —
  `/infosec/auth` → `/infosec/otp/generateV2` → `/infosec/otp/validate`), not yet wired.

## Setup / recovery

Normally nothing to do — it self-renews. If autonomous login ever fails
(token revoked), re-bootstrap:

1. Turn the mitmproxy on, open the Maccabi app on the phone, log in.
2. `./venv/bin/python bootstrap.py` — re-reads a fresh token from `~/mitm/flows`.
3. Turn the proxy off.

## Security notes

- `token.json` is a long-lived credential to your health record. chmod 600,
  readable only by your user. Treat the folder as sensitive.
- The planned SMS mode is more secure (temporary, human-in-the-loop); the
  biometric token stays only as a backup.

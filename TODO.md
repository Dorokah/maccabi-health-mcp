# Maccabi MCP — TODO / roadmap

Each unbuilt item needs **one proxy capture** of that exact screen in the app (the
`/xon` mobile backend has no swagger/WSDL/help — confirmed; capture→replay is the
only way to learn an endpoint). Turn the proxy on with
`sudo systemctl start mitmproxy`, open the screen in the Maccabi app, then turn it
off. The native route name (in brackets) is the screen to open, from the app's
own menus (`medical_file` / `all_actions`).

## Already built ✅
Autonomous biometric login · profile · approvals · messages · medical_summary ·
unread_count · medical_file · all_actions · provider_details · future_appointments ·
**specialist search (serguide, 103 specialties)** · **appointment book / cancel** ·
my_doctors · visit_types · search_slots · **notifications · tasks · visit_summary ·
inquiry_details · document** (added from the 2026-12-16 capture).

## Key finding: the LISTS come from CouchBase, not REST ⚠️
The lab-results list, the visit-summaries list and the inquiries list are NOT
served by any REST endpoint — they sync via CouchBase Sync Gateway over a BLIP
WebSocket (`/xon/CouchBase/SyncGateway/{Timeline,Public}/_blipsync`). Its REST
API (`_all_docs`/`_changes`) is blocked by the gateway (500). So per-item reads
work by id (`visit_summary(visit_id)`, `inquiry_details(id)`, lab file by
group/code) + `document(path)` for PDFs — but enumerating them needs a CouchBase
BLIP client. `notifications` and `tasks` DO surface some ids/links via REST.

## Still wanted 🎯
- [ ] **Lab results** — single file fetch known: POST `get_test_result_file/{grp}/{code}`
  with body `{"result_files":[{"result_file":"<token>"}]}`. The (grp, code, token)
  list is CouchBase-only. Options: (a) build a minimal BLIP sync client for the
  Timeline DB to pull the list; (b) keep using orenyomtov's web-portal reader for
  labs. Decide later.
- [ ] **Visit / inquiry LISTS** — same CouchBase blocker; per-id reads already work.
- [ ] **SMS login** (planned primary / per-use auth) — flow already captured
  (ID + OTP, no password: `/infosec/auth` → `/infosec/otp/generateV2?target=sms` →
  `/infosec/otp/validate?otp=` → `/infosec/response`). Not yet wired into the server.

## Reads worth adding (one capture each)
- [ ] **Referrals** `[referrals]` — הפניות list + PDF.
- [ ] **Medications & prescriptions** `[drugs_summary]` / history `[view_drugs_history]`.
- [ ] **Drug allergies / sensitivities** `[medication_sensitivity]`.
- [ ] **Vaccination record** `[immunization]` — פנקס חיסונים (+ certificate PDF).
- [ ] **Obligations** `[obligations]` and **refunds** `[refunds]` (we have `approvals`;
  these are separate screens).
- [ ] **Doctor requests & messages** `[doc_req_and_message]`.
- [ ] **Questionnaires & measurements** `[datos_questionnaire]`.
- [ ] **English medical summary** `[medical_report_english]` — handy standalone PDF.
- [ ] **Child development** `[child_development]` — if relevant.

## Actions / requests worth adding (write — add a confirm gate like book/cancel)
- [ ] **Order medications** `[drugs_order]` — reorder prescription meds. High value.
- [ ] **Pharmacy stock check** `[summon_pharmacy]` — בדיקת מלאי במכבי פארם.
- [ ] **Pre-approval for a drug** `[drug_approval_req]`.
- [ ] **Commitment request (hitchayvut)** `[obligation_req]`.
- [ ] **Refund request** `[refund_req]`.
- [ ] **Office / service appointments** `[office_summon]` (non-doctor summons).
- [ ] **Remote dermatology consult** `[dermatology_request]` — photo-based skin consult.
- [ ] **Digital membership card** `[digital_card]`.
- [ ] **Update personal details** `[personal_details_update]`.

## Leads / notes
- **Find a lab (not a doctor):** "לאיתור מעבדה" opens serguide with
  `field=168` (labs-and-therapists category). Our existing `search_specialists`
  likely finds labs/institutes too with the right field code — worth verifying and
  exposing as `search_labs`.
- **Aia assistant** `[ask_aia]`, **TYTO home diagnosis** `[tyto_main]`,
  **RED urgent care** `[maccabi_red]`, **mental health** `[mental_health]` — richer
  flows; capture only if we actually want them.
- `visits` + `results` + `visit_summary` are native/CouchBase-backed screens, so a
  single capture session can grab all of them together.

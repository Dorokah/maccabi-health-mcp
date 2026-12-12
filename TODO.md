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
my_doctors · visit_types · search_slots.

## Next capture session (highest value) 🎯
- [ ] **Lab results list** `[results]` — the list endpoint. The single-file fetch
  `get_test_result_file/{grp}/{code}` is already captured, so once we have the list
  we get full results + PDFs. Build `lab_results`.
- [ ] **Visit summaries** `[visit_summary]` — per-visit summaries (the `visits` tool
  returns empty on replay; this is the real native screen). Build `visit_summaries`.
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

#!/usr/bin/env python3
"""Local MCP server for the Maccabi (mhealth) mobile API.

Read-only access to the owner's own Maccabi health data. It logs in by itself
using the stored biometric token (maccabi_auth), caches the short-lived session,
and re-logs-in automatically when the session expires. No proxy, no phone.

Auth modes:
  * biometric  (backup, default) — uses the stored rotating biometric token.
  * sms        (primary, planned) — per-use SMS re-auth, added once that flow
                                    is captured; see README.

Token refresh: the biometric token is reusable and self-rotating, so this keeps
working on its own. If autonomous login ever fails (token revoked), capture a
fresh Maccabi login through the proxy and run bootstrap.py again.
"""
import json
import os
import time
import uuid

import httpx

import maccabi_auth as A

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
TOKEN = os.path.join(HERE, "token.json")
BASE = "https://m.mhealth.co.il"
SESSION_TTL = 120  # seconds; refresh proactively well inside Maccabi's short window

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("maccabi")
_session = {"mathken": None, "cookie_header": None, "ts": 0}


def _cfg():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def _save_token(tok):
    with open(TOKEN, encoding="utf-8") as f:
        data = json.load(f)
    data["bio_token"] = tok
    tmp = TOKEN + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, TOKEN)  # atomic rotation


def _login():
    with open(TOKEN, encoding="utf-8") as f:
        tj = json.load(f)
    res = A.login(tj["bio_token"], tj["member_id"], tj.get("member_code", "0"))
    if "error" in res:
        return res
    _session.update(mathken=res["mathken"], cookie_header=res["cookie_header"], ts=time.time())
    if res.get("next_bio_token"):
        _save_token(res["next_bio_token"])  # rotate, keep token fresh
    return res


def _ensure(force=False):
    if force or not _session["mathken"] or (time.time() - _session["ts"]) > SESSION_TTL:
        return _login()
    return {"mathken": _session["mathken"]}


def _call(method, path, body=None):
    cfg = _cfg()
    auth = _ensure()
    if "error" in auth:
        return {"error": "login failed: " + auth["error"]}

    def _do():
        h = dict(cfg["static_headers"])
        rid = str(uuid.uuid4()).upper()
        h.update({"MATHKEN": _session["mathken"], "Cookie": _session["cookie_header"],
                  "MAC-UserID": f"{cfg['member_code']}-{cfg['member_id']}",
                  "MAC-SessionID": str(uuid.uuid4()).upper(),
                  "MAC-MessageID": rid, "MAC-CorrelationID": rid, "MAC-TransactionID": rid,
                  "Accept": "*/*", "Content-Type": "application/json"})
        with httpx.Client(timeout=30, follow_redirects=False) as c:
            return c.request(method, BASE + path, headers=h,
                             json=body if body is not None else None)

    try:
        r = _do()
        if r.status_code in (302, 401, 403):  # session died; re-login once and retry
            if "error" in _ensure(force=True):
                return {"error": "session expired and re-login failed"}
            r = _do()
    except Exception as e:  # noqa: BLE001
        return {"error": f"request failed: {e}"}
    if r.status_code == 204 or not r.content:
        return {"status": r.status_code, "data": None}
    try:
        return r.json()
    except ValueError:
        return {"status": r.status_code, "text": r.text[:4000]}


def _member(cfg):
    return f"{cfg['member_code']}/{cfg['member_id']}"


# ---- tools -------------------------------------------------------------

@mcp.tool()
def profile(filters: str = "info,financial,contact,address,insurance") -> dict:
    """Member profile: personal info, financial status, insurance, contact, address.

    (The 'remark' filter is excluded by default: Maccabi's backend 500s on it.)
    Falls back to per-filter fetch, merging whatever succeeds.
    """
    cfg = _cfg()
    base = f"/xon/webapi/mac/v1/members/{_member(cfg)}/member_details_and_auth_accounts"
    res = _call("GET", f"{base}?filters={filters}")
    if isinstance(res, dict) and "logged_customer_info" in res:
        return res
    merged, failed = {}, []
    for f in filters.split(","):
        one = _call("GET", f"{base}?filters={f}")
        if isinstance(one, dict) and "logged_customer_info" in one:
            merged.update(one)
        else:
            failed.append(f)
    if merged:
        if failed:
            merged["_unavailable_filters"] = failed
        return merged
    return res


@mcp.tool()
def future_appointments() -> dict:
    """Upcoming medical appointments for the member."""
    cfg = _cfg()
    body = {"members": [{"member_id": cfg["member_id"], "member_id_code": cfg["member_code"],
                         "member_consent_for_subsidiary_information": 1}],
            "is_with_ascribed_doctor": False}
    return _call("POST", "/xon/webapi/mac/v1/members/appointments/future", body)


@mcp.tool()
def approvals() -> dict:
    """Patient approvals / commitments (hitchayvuyot)."""
    cfg = _cfg()
    return _call("GET", f"/xon/webapi/mac/v1/members/{_member(cfg)}/patient/approvals/10")


@mcp.tool()
def messages() -> dict:
    """Member-facing messages / notices from Maccabi."""
    cfg = _cfg()
    body = {"members": [{"message_ids": [1, 8, 11], "member_id_code": int(cfg["member_code"]),
                         "member_id": cfg["member_id"]}]}
    return _call("POST", f"/xon/webapi/mac/v1/members/{_member(cfg)}/messages", body)


@mcp.tool()
def medical_summary() -> dict:
    """Medical summary document (returned as a base64 HTML/PDF file when available)."""
    cfg = _cfg()
    body = {"members": [{"mem_id": cfg["member_id"], "mem_id_code": cfg["member_code"],
                         "last_update": "2000-01-01T00:00:00"}]}
    return _call("POST", f"/xon/webapi/mac/v2/members/{_member(cfg)}/summary", body)


@mcp.tool()
def unread_count() -> dict:
    """Count of unread home-screen updates."""
    cfg = _cfg()
    body = {"requested_accounts": [{"mac_id_code": cfg["member_code"],
                                    "mac_id": int(cfg["member_id"])}]}
    return _call("POST", "/xon/mobile/api/v1/home/updates/unread-count", body)


@mcp.tool()
def visits() -> dict:
    """Past visit summaries: doctor, specialization, date, recommendations, PDF link."""
    cfg = _cfg()
    return _call("GET", f"/xon/esbapi/mac/v2/members/{_member(cfg)}/visits")


@mcp.tool()
def provider_details(employee_id: str, object_id: str) -> dict:
    """Full details for a care provider (clinic, schedule, specializations).

    employee_id and object_id come from a visit (position_id / employee id) or
    from a doctor search.
    """
    body = {"retrieval_type": "5",
            "service_providers": [{"object_type": "S", "employee_id": employee_id,
                                   "object_id": object_id}]}
    return _call("POST", "/xon/esbapi/mac/v1/providers", body)


@mcp.tool()
def medical_file() -> dict:
    """The 'medical file' page: family doctor + health-management categories/links."""
    cfg = _cfg()
    body = {"user_id_code": int(cfg["member_code"]), "user_id": cfg["member_id"],
            "members": [{"id_code": int(cfg["member_code"]), "id_number": cfg["member_id"]}]}
    return _call("POST", "/xon/webapi/mac/api/v1/pages/medical-file", body)


@mcp.tool()
def all_actions() -> dict:
    """The 'all actions' menu, incl. the appointment booking/cancel category."""
    cfg = _cfg()
    body = {"user_id_code": int(cfg["member_code"]), "user_id": cfg["member_id"],
            "members": [{"member_id_code": int(cfg["member_code"]), "member_id": cfg["member_id"]}]}
    return _call("POST", "/xon/webapi/mac/api/v1/pages/all-actions", body)


# ---- appointments: search / book / cancel -----------------------------

@mcp.tool()
def my_doctors() -> dict:
    """Providers the member can book appointments with (ascribed doctors).

    Each entry has object_id + employee_id (needed for search_slots / booking),
    name, specialty, clinic address and phone.
    """
    cfg = _cfg()
    return _call("GET", f"/xon/esbapi/mac/v1/providers/available_for_appointments"
                        f"?member_id={cfg['member_id']}&member_id_code={cfg['member_code']}")


@mcp.tool()
def visit_types(object_id: str, employee_id: str) -> dict:
    """Appointment/visit types available with a given provider (e.g. '00001' regular)."""
    cfg = _cfg()
    body = {"object_id": int(object_id), "member_id": int(cfg["member_id"]),
            "employee_id": int(employee_id), "member_id_code": int(cfg["member_code"]),
            "retrieval_type_code": "1", "action_type": "1", "object_type": "S"}
    return _call("POST", "/xon/esbapi/v1/appointments/members/visit-types", body)


@mcp.tool()
def search_slots(object_id: str, employee_id: str, visit_type: str = "00001") -> dict:
    """Available appointment slots with a provider.

    Returns first_available_date and an `appointments` list; each slot carries the
    fields (provider_id, facility_code, provider_role, parent_facility_code,
    appointment date, calendars_counter) that book_appointment needs.
    """
    cfg = _cfg()
    body = {"object_type": "S", "employee_id": int(employee_id),
            "member_id_code": int(cfg["member_code"]), "visit_type": visit_type,
            "object_id": int(object_id), "member_id": int(cfg["member_id"])}
    return _call("POST", "/xon/esbapi/v1/appointments/service-providers/appointments", body)


@mcp.tool()
def book_appointment(provider_id: int, facility_code: int, appointment_date: str,
                     provider_role: str, visit_type: str = "00001",
                     calendars_counter: int = 1, parent_facility_code: int = 0,
                     phone_for_contact: str = "", confirm: bool = False) -> dict:
    """Book a real appointment. THIS CREATES A REAL APPOINTMENT.

    Always show the user the exact doctor, date and time and get an explicit yes
    BEFORE calling with confirm=True. With confirm=False this only echoes back the
    details for confirmation and books nothing. Use a slot from search_slots:
    appointment_date is its `date`, and provider_id/facility_code/provider_role/
    parent_facility_code/calendars_counter come from that same slot.
    """
    if not confirm:
        return {"will_book": {"appointment_date": appointment_date, "provider_id": provider_id,
                              "facility_code": facility_code, "visit_type": visit_type},
                "note": "Nothing booked. Show these details to the user; call again with confirm=True to book."}
    cfg = _cfg()
    body = {"phone_for_contact": phone_for_contact, "provider_id": provider_id,
            "facility_code": facility_code, "calendars_counter": calendars_counter,
            "parent_facility_code": parent_facility_code, "appointment_date": appointment_date,
            "provider_role": provider_role, "visit_type": visit_type}
    res = _call("POST", f"/xon/esbapi/mac/v2/members/{_member(cfg)}/appointments", body)
    if isinstance(res, dict) and res.get("error_code") == "00":
        res["_booked"] = True
    return res


@mcp.tool()
def cancel_appointment(appointment_id: str, confirm: bool = False) -> dict:
    """Cancel a booked appointment by its appointment_id (from book_appointment or
    future_appointments). With confirm=False it only echoes what would be cancelled.
    """
    if not confirm:
        return {"will_cancel": appointment_id,
                "note": "Nothing cancelled. Confirm with the user, then call again with confirm=True."}
    cfg = _cfg()
    return _call("DELETE", f"/xon/esbapi/mac/v2/members/{_member(cfg)}"
                           f"/appointments?appointment_id={appointment_id}")


@mcp.tool()
def raw(method: str, path: str, body_json: str = "") -> dict:
    """Call any Maccabi endpoint directly to explore new data.

    method: GET or POST. path begins with /xon/... . body_json: JSON string for POST.
    """
    body = json.loads(body_json) if body_json.strip() else None
    return _call(method.upper(), path, body)


@mcp.tool()
def auth_status() -> dict:
    """Show auth mode, member, and current session age."""
    cfg = _cfg()
    age = int(time.time() - _session["ts"]) if _session["ts"] else None
    return {"mode": "biometric (backup)", "member_id": cfg["member_id"],
            "session_age_sec": age, "logged_in": bool(_session["mathken"])}


if __name__ == "__main__":
    mcp.run()

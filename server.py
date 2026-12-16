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
SERGUIDE_UA = "MaccabiApp/103 CFNetwork/3896.300.71.2.4 Darwin/27.3.0"

# Serguide "Field" codes (specialty -> code). The full catalog is embedded in the
# serguide page (the "Fields" array of {"K":code,"V":name}); this is extracted from
# there. The app resolves names client-side (no name->code API), and the search
# response echoes the resolved name in SearchParams, which confirms a code.
SPECIALTY_CODES = {
    "ילדים": "001",
    "גינקולוגיה/נשים": "002",
    "נשים - גיל המעבר": "003",
    "כירורגיה": "004",
    "אורתופדיה": "006",
    "ילדים - אורתופדיה": "007",
    "אורתופדיה ברכיים": "008",
    "נשים - נערות ומתבגרות": "009",
    "אורתופדיה אונקולוגית": "010",
    "אורתופדיה מרפק וכתף": "011",
    "אורתופדיה קרסול וכף רגל": "012",
    "אורתופדיה עמוד שדרה": "013",
    "אורתופדיה החלפות מפרקים": "014",
    "רפואת הפה": "022",
    "גריאטריה": "023",
    "מחלות זיהומיות": "024",
    "ילדים - מחלות זיהומיות": "025",
    "אונקולוגיה": "026",
    "אונקולוגיה - גידולי שד": "027",
    "אונקולוגיה - גידולי מערכת העיכול": "028",
    "אונקולוגיה - גידולים אורולוגים": "029",
    "אונקולוגיה - גידולי ראש צוואר": "030",
    "אונקולוגיה של העין": "031",
    "המטולוגיה": "032",
    "ילדים - המטולוגיה": "033",
    "אנדוקרינולוגיה": "034",
    "ילדים - אנדוקרינולוגיה": "035",
    "ליפידים (שומנים בדם)": "036",
    "סוכרת": "037",
    "ראומטולוגיה": "040",
    "ילדים - ראומטולוגיה": "041",
    "מחלות ריאה": "042",
    "ילדים - מחלות ריאה": "043",
    "קרדיולוגיה": "044",
    "ילדים - קרדיולוגיה": "045",
    "יתר לחץ דם": "046",
    "גסטרואנטרולוגיה": "047",
    "ילדים - גסטרואנטרולוגיה": "048",
    "נפרולוגיה": "049",
    "ילדים - נפרולוגיה": "050",
    "מחלות כבד": "051",
    "אנטיקואגולנטים (נוגדי קרישה)": "052",
    "עור ומין": "053",
    "עור ומין-נגעים ממאירים": "054",
    "ילדים - עור": "055",
    "נוירולוגיה": "056",
    "ילדים - נוירולוגיה": "057",
    "ילדים - כירורגיה": "058",
    "כירורגית כלי דם": "059",
    "אורולוגיה": "060",
    "ילדים - אורולוגיה": "061",
    "אורוגינקולוגיה": "062",
    "כירורגיה פלסטית": "063",
    "כירורגיה לשחזורי שד": "064",
    "נשים - מעקב הריונות מיוחדים": "065",
    "עיניים": "067",
    "עיניים גלאוקומה": "068",
    "עיניים רשתית": "069",
    "עיניים-דלקת ענביה (הובאיטיס)": "070",
    "עיניים קרנית": "071",
    "עיניים ילדים ופזילה": "072",
    "עיניים - פלסטיקה וארובה": "073",
    "נוירואופטלמולוגיה": "074",
    "פסיכיאטריה - מבוגרים": "075",
    "פסיכיאטריה של הילד/המתבגר": "076",
    "רפואה שיקומית/פיזיקלית": "078",
    "נאונטולוגיה (ילודים ופגים)": "079",
    "גינקולוגיה אונקולוגית": "080",
    "פריון האישה": "081",
    "פריון הגבר": "082",
    "צוואר הרחם / מחלות עריה": "083",
    "גנטיקה": "084",
    "כירורגיה פרוקטולוגית": "085",
    "ילדים - הפרעת קשב ופעלתנות יתר בילדים": "086",
    "בדיקות קרדיולוגיות": "087",
    "אורתופדית כתף": "088",
    "משפחה,פנימית וכללית": "089",
    "אף אוזן וגרון": "097",
    "אימונולוגיה/אלרגולוגיה": "098",
    "ייעוץ מיני": "108",
    "טיפול בכאב": "109",
    "אולטרסאונד גינקולוגי ומיילדותי": "124",
    "כירורגיה - בריאטריה קיצור קיבה": "189",
    "כירורגיה של כף היד": "190",
    "כירורגית בית חזה": "191",
    "נוירוכירורגיה": "192",
    "קרדיולוגיה - הפרעות קצב (אלקטרופיזיולוגיה וקוצבים)": "193",
    "הפרעת קשב ופעלתנות יתר במבוגרים": "194",
    "אורתופדיה של היד": "204",
    "אולטרסאונד נשים (על קול)": "207",
    "רדיולוגיה אבחנתית": "300",
    "פתולוגיה": "302",
    "כירורגיית פה ולסתות": "304",
    "אונקולוגיה - גידולי רדיותרפיה": "307",
    "אונקולוגיה - גידולי ריאה": "308",
    "אונקולוגיה - גידולי עור": "312",
    "פסיכיאטריה של הזקנה": "350",
    "כירורגיית שד": "353",
    "כירורגיה אונקולוגית": "354",
    "נשים - אנדומטריוזיס": "356",
    "ילדים - נוירואופטלמולוגיית ילדים": "357",
    "רפואת הנקה": "358",
    "המטואונקולוגיה": "366",
}

# A rough center point for the מרכז/שפלה belt (Rishon-Nes Ziona-Rehovot), used as
# the default search origin; results come back sorted by distance from it.
CENTER_SHFELA = (31.96, 34.80)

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


def _serguide(path, body):
    """Call the serguide (doctor-search) webapi. It authenticates with the F5
    session cookies (not MATHKEN), so it reuses the cached login session and
    re-logs-in once on expiry. A single client keeps the cookie jar across the
    priming GET and the POST, which serguide requires."""
    auth = _ensure()
    if "error" in auth:
        return {"error": "login failed: " + auth["error"]}

    def _do():
        jar = httpx.Cookies()
        for part in (_session["cookie_header"] or "").split("; "):
            if "=" in part:
                k, v = part.split("=", 1)
                jar.set(k, v)
        with httpx.Client(timeout=45, follow_redirects=True, cookies=jar,
                          headers={"User-Agent": SERGUIDE_UA}) as c:
            c.get(BASE + "/serguide/heb/doctors")  # prime webview session
            return c.post(BASE + path, json=body,
                          headers={"Content-Type": "application/json",
                                   "Accept": "application/json"})

    try:
        r = _do()
        if r.status_code in (302, 401, 403):  # session died; re-login once
            if "error" in _ensure(force=True):
                return {"error": "session expired and re-login failed"}
            r = _do()
    except Exception as e:  # noqa: BLE001
        return {"error": f"serguide request failed: {e}"}
    try:
        return r.json()
    except ValueError:
        return {"status": r.status_code, "text": r.text[:4000]}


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


@mcp.tool()
def notifications() -> dict:
    """Update center: recent notifications — new doctor messages, results ready,
    appointment reminders, etc. (readable Hebrew messages with dates)."""
    cfg = _cfg()
    body = {"user_id_code": int(cfg["member_code"]), "user_id": str(cfg["member_id"]),
            "members": [{"member_id_code": int(cfg["member_code"]), "member_id": str(cfg["member_id"])}]}
    return _call("POST", "/xon/webapi/api/v1/pages/notification-center", body)


@mcp.tool()
def tasks() -> dict:
    """Home action items for the member: prescriptions to buy, forms/requests to
    handle, etc. Each task has a type, title and context (e.g. a drug to purchase)."""
    cfg = _cfg()
    body = {"user": {"mac_id_code": str(cfg["member_code"]), "mac_id": int(cfg["member_id"])},
            "requested_members": [{"mac_id_code": str(cfg["member_code"]), "mac_id": int(cfg["member_id"])}]}
    return _call("POST", "/xon/mobile/api/v1/home/tasks", body)


@mcp.tool()
def visit_summary(visit_id: str) -> dict:
    """A past visit's summary by visit_id: provider, specialization, date,
    recommendations, and a `visit_summary_pdf_link` (feed it to `document` for the
    PDF). visit_id comes from the app's timeline / a notification.
    """
    cfg = _cfg()
    return _call("GET", f"/xon/esbapi/mac/v2/members/{_member(cfg)}/visits?visit_id={visit_id}")


@mcp.tool()
def inquiry_details(inquiry_id: str) -> dict:
    """Details of a doctor request / inquiry by id, including medical_forms_details
    with a `link_pdf` per form (feed it to `document` for the PDF)."""
    cfg = _cfg()
    return _call("GET", f"/xon/webapi/mac/v2/members/{_member(cfg)}/inquiries/{inquiry_id}/details")


@mcp.tool()
def document(path: str) -> dict:
    """Fetch a stored PDF by its encrypted `path` token. The token comes from another
    record's link field — e.g. `visit_summary_pdf_link` (visit_summary) or an
    inquiry form's `link_pdf` (inquiry_details). Returns {"base64": "<pdf bytes>"}.
    """
    return _call("POST", "/xon/esbapi/mac/v1/infrastructures/pdf_storage/docs/path",
                 {"path": path})


# ---- appointments: search / book / cancel -----------------------------

@mcp.tool()
def search_specialists(specialty: str, lat: float = CENTER_SHFELA[0],
                       lon: float = CENTER_SHFELA[1], page: int = 1) -> dict:
    """Find specialist doctors by specialty near a location, each with its nearest
    available appointment and the ids needed to book.

    specialty: a Hebrew specialty name (e.g. "עיניים") or a 3-digit field code.
    lat/lon default to the center/Shfela area; results come sorted by distance.
    Each result's object_id + employee_id feed straight into search_slots /
    book_appointment. summons_type "3" = direct booking (bookable here);
    "8" = usually needs a referral or phone, so search_slots returns nothing.
    """
    cfg = _cfg()
    field = SPECIALTY_CODES.get(specialty.strip(), specialty.strip())
    body = {"Field": field, "HideHeader": "true", "PageNumber": str(page),
            "RequestId": str(uuid.uuid4()), "Source": "SearchPage",
            "ismobileapplication": "1", "lat": str(lat), "lon": str(lon),
            "member": str(cfg["member_id"]), "membercode": str(cfg["member_code"]),
            "os": "3", "ChapterId": "001", "InitiatorCode": "001", "isKosher": 0,
            "IsMobileApplication": 1, "ModuleName": "doctorssearchresults"}
    res = _serguide("/serguide/webapi/api/SearchPage/GetSearchPageSearch/", body)
    if not isinstance(res, dict) or "Items" not in res:
        return res if isinstance(res, dict) else {"error": "unexpected serguide response"}
    name = ""
    for p in res.get("SearchParams") or []:
        if p.get("Field") == "Field" and p.get("ParamTitles"):
            name = p["ParamTitles"][0]
    results = []
    for it in res.get("Items", []):
        results.append({
            "name": f"{it.get('TITEL', '')} {it.get('FIRST_NAME', '')} "
                    f"{it.get('LAST_NAME', '')}".strip(),
            "city": it.get("CITY_NAME"),
            "address": f"{it.get('STREET_NAME', '')} {it.get('HOUSE_NUMBER', '')}".strip(),
            "closest_appointment": it.get("CLOSEST_APPOINMENT"),
            "closest_appointment_date": it.get("CLOSEST_APPOINMENT_DATE"),
            "virtual_closest": it.get("VIRTUAL_CLOSEST_APPOINMENT"),
            "object_id": it.get("PositionId"),   # -> search_slots object_id
            "employee_id": it.get("Pernr"),       # -> search_slots employee_id
            "summons_type": it.get("SUMMONS_TYPE"),
            "gender": it.get("GENDER"),
            "phone": it.get("PHONENUMBERS"),
        })
    return {"specialty": name or field, "field_code": field,
            "total_results": res.get("NumberOfResults"), "num_pages": res.get("NumOfPages"),
            "results": results,
            "note": "object_id+employee_id -> search_slots/book_appointment. "
                    "summons_type 3 = direct booking; 8 = usually referral/phone."}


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

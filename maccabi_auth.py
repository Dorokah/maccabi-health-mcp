#!/usr/bin/env python3
"""Autonomous Maccabi login: turn a stored biometric token into a live session
(F5 cookies + MATHKEN), with NO proxy and NO phone. Mirrors exactly what the
iOS app does when you log in with Face ID.

Chain (all captured from the real app):
  1. GET  mac.maccabi4u.co.il/biometric/login?token=<BIO>  -> SAML payload
  2. POST m.mhealth.co.il/saml/sp/profile/post/acs (SAMLResponse,RelayState)
         -> F5 session cookies (follow redirects through /my.policy, /login, /xonc)
  3. GET  m.mhealth.co.il/xonc/infosec/token                -> MATHKEN
  4. GET  m.mhealth.co.il/xon/ExternalToken/Biometric/0/<id> -> NEXT biometric token

The biometric token rotates: each login's "next" token (step 4) is what the
next login must use. We persist it atomically so the chain self-renews.
"""
import json
import os

import httpx

UA = "MaccabiApp/103 CFNetwork/3896.300.71.2.4 Darwin/27.3.0"
MAC_HOST = "https://mac.maccabi4u.co.il"
M_HOST = "https://m.mhealth.co.il"


def login(bio_token: str, member_id: str, member_code: str = "0") -> dict:
    """Run the full chain. Returns {mathken, cookies, next_bio_token} or {error}."""
    jar = httpx.Cookies()
    with httpx.Client(timeout=30, follow_redirects=True, cookies=jar,
                      headers={"User-Agent": UA}) as c:
        # 1. biometric/login -> SAML
        r = c.get(f"{MAC_HOST}/biometric/login", params={"token": bio_token},
                  headers={"Accept": "*/*"})
        if r.status_code != 200:
            return {"error": f"biometric/login HTTP {r.status_code}", "body": r.text[:300]}
        try:
            saml = r.json()
        except ValueError:
            return {"error": "biometric/login did not return JSON", "body": r.text[:300]}
        if saml.get("status") != "ok":
            return {"error": "biometric token rejected (rotated/expired)", "body": saml}
        dest = saml["destination"]
        payload = saml["payload"]

        # 2. POST SAMLResponse to the ACS -> establishes F5 session (redirects followed)
        c.post(dest, data={"SAMLResponse": payload["SAMLResponse"],
                           "RelayState": payload.get("RelayState", "")},
               headers={"Content-Type": "application/x-www-form-urlencoded"})

        # 3. fetch MATHKEN
        t = c.get(f"{M_HOST}/xonc/infosec/token", headers={"Accept": "*/*"})
        mathken = (t.text or "").strip().strip('"')
        if not mathken.startswith("eyJ"):
            return {"error": f"infosec/token did not return a token (HTTP {t.status_code})",
                    "body": t.text[:200]}

        # 4. fetch the NEXT biometric token for rotation
        nxt = c.get(f"{M_HOST}/xon/ExternalToken/Biometric/{member_code}/{member_id}",
                    headers={"Accept": "*/*", "MATHKEN": mathken, "MAC-UserID": f"{member_code}-{member_id}"})
        next_bio = (nxt.text or "").strip().strip('"')

        cookies = {k: v for k, v in c.cookies.items()}
        return {"mathken": mathken, "cookies": cookies,
                "next_bio_token": next_bio if next_bio.startswith("eyJ") else None,
                "cookie_header": "; ".join(f"{k}={v}" for k, v in cookies.items())}


if __name__ == "__main__":
    import sys
    tok = open(sys.argv[1]).read().strip() if len(sys.argv) > 1 else sys.stdin.read().strip()
    member = os.environ.get("MAC_MEMBER")
    if not member:
        raise SystemExit("Set MAC_MEMBER=<your member id> to run this self-test.")
    res = login(tok, member_id=member)
    if "error" in res:
        print("LOGIN FAILED:", res["error"]); print(res.get("body"))
    else:
        print("LOGIN OK")
        print("  mathken   :", res["mathken"][:40], "…")
        print("  cookies   :", list(res["cookies"]))
        print("  next token:", (res["next_bio_token"] or "NONE")[:40], "…")

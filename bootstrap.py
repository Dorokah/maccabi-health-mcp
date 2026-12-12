#!/usr/bin/env python3
"""One-time bootstrap: pull the freshest biometric token, member id, and the
static MAC-* header template out of the mitmproxy capture, and write them to
token.json (secret) + config.json. Run this once after capturing a Maccabi app
login through the proxy; afterwards the server logs in on its own and the proxy
is no longer needed. Re-run only if autonomous login ever stops working."""
import json
import glob
import os
import re

FLOW_DIR = os.path.expanduser("~/mitm/flows")
HERE = os.path.dirname(os.path.abspath(__file__))

STATIC = {  # constant per-app headers (lower-cased match, original case kept)
    "mac-consumerchannel", "mac-sysid", "mac-appversion", "mac-consumersysid",
    "mac-consumerappid", "mac-appid", "mac-os", "mac-from", "mac-messageversion",
    "user-agent",
}


def main():
    bio = None          # freshest biometric token (ExternalToken/Biometric response)
    static = None       # MAC-* header template from any authenticated request
    member = code = None
    for path in sorted(glob.glob(os.path.join(FLOW_DIR, "*.jsonl"))):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            u = r["url"]
            if "ExternalToken/Biometric" in u and isinstance(r["res_body"], str) \
                    and r["res_body"].startswith("eyJ"):
                bio = r["res_body"].strip()
            if "m.mhealth.co.il/xon/webapi" in u:
                hdrs = r["req_headers"]
                uid = next((v for k, v in hdrs.items() if k.lower() == "mac-userid"), "")
                if uid:
                    code, _, member = uid.partition("-")
                    static = {k: v for k, v in hdrs.items() if k.lower() in STATIC}
    if not bio:
        raise SystemExit("No biometric token found. Capture a Maccabi login through the proxy first.")
    if not (member and static):
        raise SystemExit("No authenticated member request found in the capture.")

    tok_path = os.path.join(HERE, "token.json")
    with open(os.open(tok_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"bio_token": bio, "member_id": member, "member_code": code or "0"},
                  f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"member_id": member, "member_code": code or "0",
                   "static_headers": static}, f, ensure_ascii=False, indent=2)
    print(f"bootstrap ok: member={member} code={code} bio_token_len={len(bio)} "
          f"static_headers={sorted(static)}")


if __name__ == "__main__":
    main()

#!/usr/bin/env bash
# Re-bootstrap after a fresh app login through the proxy (only if autonomous
# login ever stops working). Normally not needed — the server self-renews.
cd "$(dirname "$0")"
./venv/bin/python bootstrap.py

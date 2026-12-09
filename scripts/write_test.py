#!/usr/bin/env python3
"""Documented first write test through the running gateway (uses the full safety gate).

Nothing is written unless the gateway was started with writes.enabled: true AND the datapoint is
released (writes.test_release in the local config/config.yaml). Each step writes ONE value, reads it back
through the gateway and appends the result to docs/write-test-protocol.md.

  identity   write the CURRENT value again (nothing changes; proves the write telegram + read-back)
  change     write a new value (--to)
  restore    write the original value stored by `identity` back

Requires --approved: only pass it after the owner has explicitly approved this test in chat.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data" / "write-test-state.json"
PROTOCOL = ROOT / "docs" / "write-test-protocol.md"


def call(base: str, token: str, method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(
        f"{base}/api/v1{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {"detail": str(e)}


def target(base, token, name):
    for cid, roles in call(base, token, "GET", "/heating-circuits")[1].items():
        for role, v in roles.items():
            if isinstance(v, dict) and v.get("name") == name:
                return f"/heating-circuits/{cid}", role
    for role, v in call(base, token, "GET", "/hot-water")[1].items():
        if isinstance(v, dict) and v.get("name") == name:
            return "/hot-water", role
    sys.exit(f"{name} has no write route")


def log(text: str) -> None:
    PROTOCOL.parent.mkdir(exist_ok=True)
    new = not PROTOCOL.exists()
    with PROTOCOL.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("# Protokoll Schreibtests\n\nJeder Eintrag ist ein einzelner Schreibzugriff über das Gateway, mit Rücklesen.\n")
        fh.write(text + "\n")


def main() -> None:
    global STATE, PROTOCOL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["identity", "change", "restore", "status"])
    ap.add_argument("--datapoint", default="room_setpoint_normal_m2")
    ap.add_argument("--to", type=float)
    ap.add_argument("--base-url", default="http://localhost:8080")
    ap.add_argument("--token-file", default=str(ROOT / "data" / "api_token"))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--protocol", default=str(PROTOCOL))
    ap.add_argument("--approved", action="store_true", help="owner approved this exact step in chat")
    a = ap.parse_args()
    token = Path(a.token_file).read_text().strip()
    STATE, PROTOCOL = Path(a.state), Path(a.protocol)

    st, caps = call(a.base_url, token, "GET", "/capabilities")
    spec = next((w for w in caps.get("writable_datapoints", []) if w["name"] == a.datapoint), None)
    st, vals = call(a.base_url, token, "GET", "/values")
    cur = vals[a.datapoint]
    print(f"{a.datapoint}: current={cur['value']} {cur['unit'] or ''} fresh={not cur['stale'] and cur['valid']}")
    print(f"gateway writes_enabled={caps.get('writes_enabled')} released={bool(spec and spec['writable_now'])}")
    if a.step == "status":
        return
    if not a.approved:
        sys.exit("refused: --approved is missing (explicit owner approval required)")
    if not (spec and spec["writable_now"]):
        sys.exit("refused by gateway state: writes are not enabled or the datapoint is not released")
    if cur["stale"] or not cur["valid"]:
        sys.exit("refused: current value is not fresh")

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if a.step == "identity":
        value = cur["value"]
        state[a.datapoint] = {"original": value, "taken": datetime.now().isoformat(timespec="seconds")}
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state))
    elif a.step == "change":
        if a.datapoint not in state:
            sys.exit("run `identity` first (it records the original value)")
        if a.to is None:
            sys.exit("--to is required")
        value = a.to
    else:
        if a.datapoint not in state:
            sys.exit("no stored original value")
        value = state[a.datapoint]["original"]

    path, role = target(a.base_url, token, a.datapoint)
    status, body = call(a.base_url, token, "PATCH", path, {role: value})
    ok = status == 200
    res = body.get("results", [{}])[0] if ok else {}
    stamp = datetime.now().isoformat(timespec="seconds")
    log(f"\n## {stamp}  {a.datapoint}  Schritt: {a.step}\n"
        f"- Zielwert: {value}\n- HTTP: {status}\n"
        + (f"- vorher: {res.get('previous')}, zurückgelesen: {res.get('confirmed')}, bestätigt: {res.get('verified')}\n" if ok
           else f"- Fehler: {json.dumps(body, ensure_ascii=False)}\n"))
    print(json.dumps(body, ensure_ascii=False, indent=2))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()

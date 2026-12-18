"""The MCP tool x1_upload over the protocol, with a fake X1 (no network). Usage: python test_mcp_upload.py <export.zip>"""
import base64
import io
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from gira_logic import config, deploy, server, totp, upload, x1
from gira_logic.edit import LogicEditor

config.CONFIG_FILE = Path("no-such-config")  # never use a real login in tests
export = Path(sys.argv[1]).read_bytes()
state = {"project": export, "sent": []}
ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print("PASS" if cond else "FAIL", text)


def fake_send(url, payload, user, password, confirmation):
    state["sent"].append(payload)
    state["project"] = payload
    return 200, ""


server.export_login = lambda *a: ("10.0.0.1", "user", "not-a-real-password", "ab" * 32)
x1.fetch_export = lambda *a: state["project"]
upload.send_import = fake_send
server.UPLOAD_WAIT = 0




def rpc(method, params):
    """One request through the server's handler; returns (text, is_error)."""
    out, real = io.StringIO(), sys.stdout
    sys.stdout = out
    try:
        server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    finally:
        sys.stdout = real
    result = json.loads(out.getvalue())["result"]
    return result["content"][0]["text"], result["isError"]


def tool(name, **arguments):
    return rpc("tools/call", {"name": name, "arguments": arguments})[0]


def prepare(path, **more):
    text = tool("x1_upload", path=path, **more)
    found = re.search(r"Plan ([0-9a-f]{8})", text)
    return text, found.group(1) if found else None


def current_code(offset=0):
    return totp.code_at(secret, int(time.time() // totp.STEP) + offset)


# RFC 6238 test vectors (SHA-1)
rfc = base64.b32encode(b"12345678901234567890").decode()
check([totp.code_at(rfc, t // 30, 8) for t in (59, 1111111109, 2000000000)] == ["94287082", "07081804", "69279037"],
      "codes match RFC 6238")

with tempfile.TemporaryDirectory() as tmp:
    deploy.BACKUP_DIR = Path(tmp, "backups")
    totp.KEY_FILE, totp.STATE_FILE = Path(tmp, "key"), Path(tmp, "state")
    editor = LogicEditor(export)
    editor.apply([{"op": "create_page", "name": "Mock test page"}])
    edited = str(Path(tmp, "edited.zip"))
    Path(edited).write_bytes(editor.to_bytes())

    text, plan = prepare(edited)
    check(plan is None and "--setup-code" in text and not state["sent"], "without a set-up code nothing can be sent")
    secret = totp.new_secret()
    totp.save_secret(secret)

    text, plan = prepare(edited, dry_run=True)
    check(plan is None and "Dry run" in text and not state["sent"], "dry run prepares nothing")
    text, plan = prepare(edited)
    check(plan and "NOT SENT YET" in text and "10.0.0.1" in text and not state["sent"], "preparing sends nothing")
    check(secret not in text, "the secret never appears in an answer")
    wrong = "000000" if current_code() != "000000" else "111111"
    check("Wrong" in tool("x1_upload_confirm", plan=plan, code=wrong) and not state["sent"], "wrong code: nothing sent")
    check("No such" in tool("x1_upload_confirm", plan="deadbeef", code=current_code()) and not state["sent"],
          "unknown plan: nothing sent")

    def change_device():
        other = LogicEditor(export)
        other.apply([{"op": "create_page", "name": "Changed elsewhere"}])
        state["project"] = upload.build_upload_plan(other.to_bytes(), export).payload

    change_device()
    check("changed since" in tool("x1_upload_confirm", plan=plan, code=current_code(-1)) and not state["sent"],
          "device changed after preparing: nothing sent")
    text, plan = prepare(edited)
    check(plan is None and "PROBLEM" in text, "outdated file is refused while preparing")

    state["project"] = export
    text, plan = prepare(edited)
    code = current_code()
    result = tool("x1_upload_confirm", plan=plan, code=code)
    check(len(state["sent"]) == 1 and "HTTP 200" in result, "right code: sent exactly once")
    check("No such" in tool("x1_upload_confirm", plan=plan, code=current_code(1)) and len(state["sent"]) == 1,
          "a plan is used only once")

    state["project"] = export
    text, plan = prepare(edited)
    check("used" in tool("x1_upload_confirm", plan=plan, code=code) and len(state["sent"]) == 1,
          "a code is used only once")
    for _ in range(totp.MAX_FAILURES):
        tool("x1_upload_confirm", plan=plan, code=wrong)
    check("locked" in tool("x1_upload_confirm", plan=plan, code=current_code(1)) and len(state["sent"]) == 1,
          "locked after too many wrong codes")
    check(len(list(deploy.BACKUP_DIR.iterdir())) >= 1, "a backup was written")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

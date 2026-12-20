"""The MCP tool x1_upload over the protocol, with a fake X1 (no network). Usage: python test_mcp_upload.py <export.zip>"""
import io
import json
import re
import sys
import tempfile
from pathlib import Path

from gira_logic import config, deploy, server, upload, x1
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


def rpc_tools():
    out, real = io.StringIO(), sys.stdout
    sys.stdout = out
    try:
        server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    finally:
        sys.stdout = real
    return {t["name"]: t for t in json.loads(out.getvalue())["result"]["tools"]}


def prepare(path, **more):
    text = tool("x1_upload", path=path, **more)
    found = re.search(r"Plan ([0-9a-f]{8})", text)
    return text, found.group(1) if found else None


with tempfile.TemporaryDirectory() as tmp:
    deploy.BACKUP_DIR = Path(tmp, "backups")
    editor = LogicEditor(export)
    editor.apply([{"op": "create_page", "name": "Mock test page"}])
    edited = str(Path(tmp, "edited.zip"))
    Path(edited).write_bytes(editor.to_bytes())

    text, plan = prepare(edited, dry_run=True)
    check(plan is None and "Dry run" in text and not state["sent"], "dry run prepares nothing")
    text, plan = prepare(edited)
    check(plan and "NOT SENT YET" in text and "10.0.0.1" in text and not state["sent"], "preparing sends nothing")
    check("No such" in tool("x1_upload_confirm", plan="deadbeef") and not state["sent"], "unknown plan: nothing sent")
    listed = rpc_tools()
    check("explicitly approved" in listed["x1_upload_confirm"]["description"]
          and listed["x1_upload_confirm"]["annotations"]["destructiveHint"]
          and listed["x1_upload_confirm"]["inputSchema"]["required"] == ["plan"],
          "the sending tool asks for the user's approval and is marked destructive")

    def change_device():
        other = LogicEditor(export)
        other.apply([{"op": "create_page", "name": "Changed elsewhere"}])
        state["project"] = upload.build_upload_plan(other.to_bytes(), export).payload

    change_device()
    check("changed since" in tool("x1_upload_confirm", plan=plan) and not state["sent"],
          "device changed after preparing: nothing sent")
    text, plan = prepare(edited)
    check(plan is None and "PROBLEM" in text, "outdated file is refused while preparing")

    state["project"] = export
    text, plan = prepare(edited)
    result = tool("x1_upload_confirm", plan=plan)
    check(len(state["sent"]) == 1 and "HTTP 200" in result, "confirmed: sent exactly once")
    check("No such" in tool("x1_upload_confirm", plan=plan) and len(state["sent"]) == 1, "a plan is used only once")
    check(len(list(deploy.BACKUP_DIR.iterdir())) >= 1, "a backup was written")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

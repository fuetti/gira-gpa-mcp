"""Smoke test: starts the server as a subprocess and talks MCP over stdio.
Usage: python smoke_test.py <project.zip|project.gpa>
"""
import json
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
proc = subprocess.Popen(
    [sys.executable, os.path.join(here, "run_server.py")],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    text=True, encoding="utf-8",
)
_id = 0


def rpc(method, params=None, notify=False):
    global _id
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if not notify:
        _id += 1
        msg["id"] = _id
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    if notify:
        return None
    return json.loads(proc.stdout.readline())


failed = []


def call(name, expect_error=False, **args):
    r = rpc("tools/call", {"name": name, "arguments": args})
    res = r["result"]
    if res["isError"] != expect_error:
        failed.append(f"{name}: {res['content'][0]['text'][:200]}")
    return res["content"][0]["text"], res["isError"]


init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "0"}})
print("initialize ->", init["result"]["serverInfo"], init["result"]["protocolVersion"])
rpc("notifications/initialized", notify=True)
tools = rpc("tools/list")["result"]["tools"]
print("tools:", [t["name"] for t in tools])

print(call("list_logic_pages", expect_error=True)[0][:200], "(expected: error before load)")
print(call("load_project", source=sys.argv[1]))
txt, _ = call("list_logic_pages")
print(txt[:700])
page = txt.split("  |")[0]  # first page of whatever project was given
print("---- describe", page)
print(call("describe_logic_page", page=page)[0][:2500])
print("---- validate whole project (warnings+)")
print(call("validate_logic", min_severity="warning")[0][:1800])
print("---- find_datapoints 'a'")
print(call("find_datapoints", query="a", limit=5)[0][:900])
print("---- datapoint_usage 'a'")
print(call("datapoint_usage", query="a")[0][:900])
print("---- node types")
print(call("list_node_types")[0][:1200])
print("---- group addresses (prefix 1/)")
print(call("list_group_addresses", prefix="1/")[0][:600])
print("---- trace_group_address 1/2/3 from")
print(call("trace_group_address", ga="1/2/3", depth=1)[0][:900])
print("---- trace_group_address 1/2/4 to")
print(call("trace_group_address", ga="1/2/4", direction="to")[0][:500])
print("---- node libraries")
print(call("list_node_libraries")[0][:500])
print("---- mermaid")
print(call("page_graph_mermaid", page=page)[0][:400])
print("---- error case")
print(call("describe_logic_page", expect_error=True, page="gibt-es-nicht"))
proc.stdin.close()
proc.wait(timeout=10)
err = proc.stderr.read()
print("stderr:", err[:500] if err else "(empty)")

for line in failed:
    print('FAIL', line)
print('ALL PASS' if not failed else 'FAILED')
sys.exit(1 if failed else 0)

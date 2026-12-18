"""Edit a COPY in memory, save to a temp file, reload and verify.  Usage: python test_edit.py <project.gpa|export.zip>"""
import sys
import tempfile
import zipfile
from pathlib import Path

from gira_logic.edit import EditError, LogicEditor
from gira_logic.project import Project
from gira_logic.validate import summarize, validate_page, validate_project
from gira_logic import config  # noqa: E402

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests

data = Path(sys.argv[1]).read_bytes()
before = Project(data)
base = summarize(validate_project(before))
STALE = {"W001", "W002"}  # outdated IsConnected flags, which editing a page repairs
ed = LogicEditor(data, sys.argv[1])
ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + text)


# copy every page: the copy must show exactly the same page findings as the original
for page in list(before.pages.values()):
    ed.apply([{"op": "copy_page", "page": page.id, "name": "copy " + page.id}])
prj = ed.project()
differing = [p.name for p in before.pages.values()
             if sorted(i.code for i in validate_page(prj, prj.find_page("copy " + p.id)) if i.code[0] != "I" and i.code not in STALE)
             != sorted(i.code for i in validate_page(before, p) if i.code[0] != "I" and i.code not in STALE)]
check(not differing, f"{len(before.pages)} page copies show the same errors/warnings as their originals {differing[:3]}")
ed.changes = {}

# build a small new page from an existing gate
ed.apply([
    {"op": "create_page", "name": "MCP Test", "ref": "p"},
    {"op": "add_node", "page": "p", "type": "OrGate", "name": "A", "ref": "a", "values": {"InputCount": 2}},
    {"op": "add_node", "page": "p", "type": "OrGate", "name": "B", "ref": "b", "values": {"InputCount": 3}},
    {"op": "connect", "page": "p", "from": "a", "from_port": "Output", "to": "b", "to_port": "Input3"},
])
prj = ed.project()
page = prj.find_page("MCP Test")
codes = [i.code for i in validate_page(prj, page)]
check(len(page.nodes) == 2 and len(page.connections) == 1, "new page with 2 nodes and 1 connection")
check(page.state == "UNASSIGNED", "new page is parked")
check(not {"E001", "E002", "W001", "W002"} & set(codes), f"no structural findings ({codes})")
check(sorted(len([q for q in n.inputs if q.name != "InputCount"]) for n in page.nodes.values()) == [2, 3],
      "input count applied")

# a failing batch leaves nothing behind
snapshot = dict(ed.changes)
try:
    ed.apply([{"op": "create_page", "name": "half"}, {"op": "connect", "page": "half", "from": "x", "to": "y"}])
    check(False, "bad batch rejected")
except EditError:
    check(ed.changes == snapshot, "bad batch rejected and rolled back")

with tempfile.TemporaryDirectory() as tmp:
    out = ed.save(str(Path(tmp, "edited.gpa")))
    again = Project(out.read_bytes())
    check(len(again.pages) == len(before.pages) + 1, "saved file reloads with one more page")
    check(summarize(validate_project(again))["error"] == base["error"], "no new errors project-wide")
    with zipfile.ZipFile(sys.argv[1]) as a, zipfile.ZipFile(out) as b:
        check(all(a.read(n) == b.read(n) for n in a.namelist()), "all original entries are byte-identical")
    try:
        ed.save(str(out))
        check(False, "no overwrite")
    except EditError:
        check(True, "existing file is not overwritten")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

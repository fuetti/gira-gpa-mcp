"""The errors GPA's own check reports, and new timer nodes. Usage: python test_gpa_rules.py <export.zip>"""
import sys
import tempfile
from pathlib import Path

from gira_logic import deploy
from gira_logic.edit import LogicEditor
from gira_logic.validate import validate_page

export = Path(sys.argv[1]).read_bytes()
ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print("PASS" if cond else "FAIL", text)


def state(editor, name="Rule test"):
    project = editor.project()
    page = project.find_page(name)
    return page, validate_page(project, page)


def messages(issues, code):
    return [i.message for i in issues if i.code == code]


editor = LogicEditor(export)
devices = [p for p in editor.project().pages.values() if p.assigned]
editor.apply([{"op": "create_page", "name": "Rule test"},
              {"op": "add_node", "page": "Rule test", "type": "OnOffDelay", "name": "timer", "ref": "t"}])
page, issues = state(editor)
timer = next(iter(page.nodes.values()))
check(timer.port("Restart", True) is None and timer.port("HasRestart", True).value == "No",
      "a new timer has no restart input")
check(messages(issues, "E009") == ["Input 'Input' is not connected."], "its unconnected input is an error")

editor.apply([{"op": "set_node", "page": "Rule test", "node": "n1", "values": {"HasRestart": "Yes"}}])
page, issues = state(editor)
timer = next(iter(page.nodes.values()))
port = timer.port("Restart", True)
check(port is not None and port.wireable and port.value == "FALSE", "switching restart on adds the input")
check("Input 'Restart' is not connected." in messages(issues, "E009"), "which GPA wants connected, value or not")

editor.apply([{"op": "set_node", "page": "Rule test", "node": "n1", "values": {"HasRestart": "No"}}])
check(next(iter(state(editor)[0].nodes.values())).port("Restart", True) is None, "switching it off removes it")

with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp, "edited.zip")
    editor.apply([{"op": "assign_page", "page": "Rule test", "assigned": True}])
    target.write_bytes(editor.to_bytes())
    prepared = deploy.prepare(export, Path(tmp, "backup.zip"), target.read_bytes(), False, "10.0.0.1")
    check(any("GPA" in p and "Input" in p for p in prepared.problems), "the upload refuses new errors")

    clean = LogicEditor(export)
    clean.apply([{"op": "create_page", "name": "Empty test"}])
    prepared = deploy.prepare(export, Path(tmp, "backup.zip"), clean.to_bytes(), False, "10.0.0.1")
    check(not any("GPA" in p for p in prepared.problems), "errors the device already has do not block")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

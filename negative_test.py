"""Negative test: break a copy of a project on purpose and check that the validator reports it.
Usage: python negative_test.py <project.zip>
"""
import io
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gira_logic.project import Project  # noqa: E402
from gira_logic.validate import validate_project  # noqa: E402
from gira_logic import config  # noqa: E402

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests

src = zipfile.ZipFile(sys.argv[1])
buf = io.BytesIO()
did = {"conn": False, "port": False, "dp": False, "lib": False}
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
    for info in src.infolist():
        data = src.read(info.filename)
        n = info.filename
        if "/logicconnections/" in n and not did["conn"]:
            t = data.decode("utf-8")
            t = re.sub(r"<conf:To>.*?</conf:To>", "<conf:To>00000000-0000-0000-0000-000000000000</conf:To>", t, count=1)
            data, did["conn"] = t.encode("utf-8"), True
        elif "/logicconnections/" in n and not did["port"]:
            t = data.decode("utf-8")
            t = re.sub(r"<conf:ToName>.*?</conf:ToName>", "<conf:ToName>NoSuchPort</conf:ToName>", t, count=1)
            data, did["port"] = t.encode("utf-8"), True
        elif "/logicnodes/" in n and "Nodes.DatapointEvent" in data.decode("utf-8") and not did["dp"]:
            t = data.decode("utf-8")
            t = re.sub(r'(Type="datapoint" EntityId=")([^"]*?)(\$[0-9a-f-]{36})"', r'\1\2$deadbeef-0000-0000-0000-000000000000"', t, count=1)
            data, did["dp"] = t.encode("utf-8"), True
        elif "/logicnodes/" in n and "Nodes.AndGate" in data.decode("utf-8") and not did["lib"]:
            t = data.decode("utf-8")
            t = re.sub(r"<conf:FileContainerId>.*?</conf:FileContainerId>", "<conf:FileContainerId>11111111-1111-1111-1111-111111111111</conf:FileContainerId>", t, count=1)
            data, did["lib"] = t.encode("utf-8"), True
        out.writestr(info, data)

prj = Project(buf.getvalue())
codes = {}
for i in validate_project(prj):
    if i.severity == "error":
        codes.setdefault(i.code, []).append(i.message[:110])
print("injected:", did)
for c, m in sorted(codes.items()):
    print(c, len(m), "e.g.", m[0])
expected = {"E001", "E002", "E003", "E004"}
print("PASS" if expected <= set(codes) else f"FAIL, missing {expected - set(codes)}")

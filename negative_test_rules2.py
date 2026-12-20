"""Mutation test for the semantic rules E009, E012, W012, W013, W014, W015.
Usage: python negative_test_rules2.py <project.zip>
Each rule is triggered on its own copy and must show up as a *new* finding compared with the untouched project.
"""
import io
import os
import re
import sys
import zipfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gira_logic.project import Project  # noqa: E402
from gira_logic.validate import validate_project  # noqa: E402
from gira_logic import config  # noqa: E402

config.CONFIG_FILE = __import__("pathlib").Path("no-such-config")  # never use a real login in tests

path = sys.argv[1]
raw = open(path, "rb").read()
base_prj = Project(raw)
base = Counter(i.code for i in validate_project(base_prj))
zin = zipfile.ZipFile(io.BytesIO(raw))
names = zin.namelist()


def file_for(kind, eid):
    return next(n for n in names if f"/{kind}/${eid}.xml" in n)


def node_file(n):
    return file_for("logicnodes", n.id)


def rebuild(edits, drop=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for info in zin.infolist():
            if info.filename in drop:
                continue
            data = zin.read(info.filename)
            if info.filename in edits:
                data = edits[info.filename](data.decode("utf-8")).encode("utf-8")
            out.writestr(info.filename, data)  # by name: writestr(ZipInfo) would mutate the source entry's CRC/size
    return Project(buf.getvalue())


def new_codes(prj):
    now = Counter(i.code for i in validate_project(prj))
    return {c: now[c] - base.get(c, 0) for c in now if now[c] > base.get(c, 0)}


pages = [p for p in base_prj.pages.values() if p.assigned]  # parked pages are not linted in project mode
results = {}

# E009: gate with InputCount larger than the wired inputs
for p in pages:
    g = next((n for n in p.nodes.values() if n.type.endswith("AndGate")), None)
    if g:
        cnt = g.port("InputCount", True)
        f = node_file(g)
        mut = lambda t, c=cnt: re.sub(r'(Name="InputCount"[^>]*?Value=")%s(")' % c.value, lambda m: f"{m.group(1)}{int(c.value) + 1}{m.group(2)}", t) if 'Value="%s" Name="InputCount"' % c.value not in t else t.replace('Value="%s" Name="InputCount"' % c.value, 'Value="%d" Name="InputCount"' % (int(c.value) + 1))
        results["E009"] = new_codes(rebuild({f: mut}))
        break

# W012: action input declared STRING for a Binary data point
for p in pages:
    a = next((n for n in p.nodes.values() if n.type.endswith("DatapointAction")
              and (d := base_prj.datapoint(n.datapoint.datapoint_path)) and d.value_type == "Binary"), None)
    if a:
        f = node_file(a)
        results["W012"] = new_codes(rebuild({f: lambda t: t.replace('Name="Input" IsVisible="True" EffectivePortType="BINARY"', 'Name="Input" IsVisible="True" EffectivePortType="STRING"', 1)}))
        break

# E012: source output type STRING feeding a BINARY input
done = False
for p in pages:
    for c in p.connections:
        s, d = p.nodes.get(c.src), p.nodes.get(c.dst)
        if s and d:
            sp, dp = s.port(c.src_port, False), d.port(c.dst_port, True)
            if sp and dp and sp.port_type == "BINARY" and dp.port_type == "BINARY":
                f = node_file(s)
                results["E012"] = new_codes(rebuild({f: lambda t, nm=c.src_port: re.sub(r'(<conf:Parameter Name="%s"[^>]*EffectivePortType=")BINARY"' % re.escape(nm), r'\1STRING"', t, count=1)}))
                done = True
                break
    if done:
        break

# W015: data point disabled
for p in pages:
    e = next((n for n in p.nodes.values() if n.type.endswith("DatapointEvent") and n.datapoint
              and base_prj.datapoint(n.datapoint.datapoint_path) and base_prj.datapoint(n.datapoint.datapoint_path).kind == "knxdatapoints"), None)
    if e:
        full = f"projects/${base_prj.project_id}/" + e.datapoint.datapoint_path.lstrip("/") + ".xml"
        results["W015"] = new_codes(rebuild({full: lambda t: t.replace("<conf:Enabled>true</conf:Enabled>", "<conf:Enabled>false</conf:Enabled>", 1)}))
        break

# W014: node keeps its outputs but loses every incoming connection
done = False
for p in pages:
    for n in p.nodes.values():
        wire = [q for q in n.inputs if q.wireable]
        outs = [c for c in p.connections if c.src == n.id]
        ins = [c for c in p.connections if c.dst == n.id]
        if wire and outs and ins and not n.type.endswith("DatapointAction"):
            drop = {file_for("logicconnections", c.id) for c in ins}
            results["W014"] = new_codes(rebuild({}, drop=drop))
            done = True
            break
    if done:
        break

# W013: fed node loses every outgoing connection
done = False
for p in pages:
    for n in p.nodes.values():
        outs = [c for c in p.connections if c.src == n.id]
        ins = [c for c in p.connections if c.dst == n.id]
        if n.outputs and outs and ins and not n.type.endswith("DatapointAction"):
            drop = {file_for("logicconnections", c.id) for c in outs}
            results["W013"] = new_codes(rebuild({}, drop=drop))
            done = True
            break
    if done:
        break

ok = True
for code in ("E009", "E012", "W012", "W013", "W014", "W015"):
    got = results.get(code, {})
    hit = code in got
    ok &= hit
    print(f"{code}: {'OK ' if hit else 'MISSING'} new findings: {got}")
print("PASS" if ok else "FAIL")

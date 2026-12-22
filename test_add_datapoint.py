"""add_datapoint on a COPY in memory, offline.  Usage: python test_add_datapoint.py <project.gpa|export.zip>

Picks a free group address from the project's own group address list; nothing of the archive is printed.
"""
import collections
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from gira_logic import config, deploy, upload
from gira_logic.edit import EditError, LogicEditor, _dpt_of, _dump, _logical_name, new_datapoint
from gira_logic.project import NS, Project, ga_to_text
from gira_logic.validate import validate_page, validate_project

config.CONFIG_FILE = Path("no-such-config")  # never use a real login in tests

source = Path(sys.argv[1])
data = source.read_bytes()
before = Project(data)
ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + text)


def text(e, tag):
    c = e.find(NS + tag)
    return (c.text or "") if c is not None else ""


with zipfile.ZipFile(source) as z:
    names = z.namelist()
    raw_dps = {n: z.read(n) for n in names if re.search(r"/knxdatapoints/\$[^/]+\.xml$", n)}
    infos = [ET.fromstring(z.read(n)) for n in names if re.search(r"/knxgroupaddressinformations/\$[^/]+\.xml$", n)]
dps = [ET.fromstring(v) for v in raw_dps.values()]

# the assumptions the operation rests on, checked against the data points GPA wrote
def plain(b):
    return re.sub(rb"<conf:(\w+)></conf:\1>", rb"<conf:\1 />", b)


def with_comments(b):
    return ET.fromstring(b, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))


usual = [v for v in raw_dps.values() if v.startswith(b"<conf:KnxDataPoint xmlns:conf=")]  # not the odd attribute order
check(len(usual) >= len(raw_dps) - 2 and all(_dump(with_comments(v)) == plain(v) for v in usual),
      f"{len(raw_dps)} data points round-trip byte-identical apart from the two empty element styles")
used = {text(e, t) for e in dps for t in ("ReadGroupAddress", "WriteGroupAddress")}
types = {text(e, "DataTypeKnx") for e in dps}
info_by_ga = {text(i, "GAValue"): i for i in infos}
agree = collections.Counter()
for e in dps:
    i = info_by_ga.get(text(e, "ReadGroupAddress"))
    m = re.fullmatch(r"DPST-(\d+)-(\d+)", text(i, "TypeUrn")) if i is not None else None
    if m:
        agree[text(e, "DataTypeKnx") == f"{int(m[1])}.{int(m[2]):03d}"] += 1
check(agree[True] > 3 * agree[False], f"DPST-a-b <-> a.00b holds for {agree[True]} of {sum(agree.values())} data points "
                                      "(the others were retyped in GPA)")
rule = sum(_logical_name(text(e, "EntityName")) == text(e, "LogicalName") for e in dps)
check(rule >= 0.85 * len(dps), f"LogicalName rule holds for {rule} of {len(dps)} (the rest were renamed)")
check(_logical_name("1 a_ü(&) €") == "l-1a5FFC28262920AC", "LogicalName: hex codes, blanks dropped, leading digit")


def dpt_of(info):
    m = re.fullmatch(r"DPST-(\d+)-(\d+)", text(info, "TypeUrn"))
    return f"{int(m[1])}.{int(m[2]):03d}" if m else ""


def free(info):
    return text(info, "GAValue") not in used and ga_to_text(text(info, "GAValue"))


# any free 1.001 address
binary = sorted((i for i in infos if free(i) and dpt_of(i) == "1.001"), key=lambda i: int(text(i, "GAValue")))
info = binary[0]
ga, value = ga_to_text(text(info, "GAValue")), text(info, "GAValue")
name = "MCP Test (" + ga.replace("/", "-") + ") STATUS_ü BOOL"
print("using group address", ga)

ed = LogicEditor(data, str(source))
message = ed.apply([{"op": "add_datapoint", "name": name, "ga": ga}])[0]
new = [n for n, c in ed.changes.items() if c is not None]
check(len(ed.changes) == 1 and len(new) == 1, "exactly one new file")
path, blob = new[0], ed.changes[new[0]]
channel = next(iter(raw_dps)).rsplit("/knxdatapoints/", 1)[0]
check(path.startswith(channel + "/knxdatapoints/$") and path not in names, "it lies in the KNX-GA channel folder")
e = ET.fromstring(blob)
uid = path.rsplit("$", 1)[1][:-4]
check(message == f"1. created data point '{name}' (1.001, GA {ga}) id={uid}" and text(e, "EntityId") == uid, message[:60])
want = {"EntityName": name, "LogicalName": _logical_name(name), "DataTypeKnx": "1.001", "ReadGroupAddress": value,
        "WriteGroupAddress": value, "ReadOperation": "true", "WriteOperation": "true", "EventOperation": "true",
        "EventAlways": "true", "Enabled": "true", "Visible": "true", "Author": "", "DefaultValueInit": "none"}
wrong = [k for k, v in want.items() if text(e, k) != v]
check(not wrong, f"expected field values {wrong}")
check(text(e, "ValueTypeUrn").endswith(".Binary") and text(e, "DataPointTypeUrn").endswith(".Binary"), "binary type")
check(text(e, "Created").endswith("Z") and text(e, "LastModified") >= text(e, "Created"), "timestamps set")
check(not blob.startswith(b"\xef\xbb\xbf") and blob.count(b"\n") == blob.count(b"\r\n") > 0
      and blob.endswith(b"</conf:KnxDataPoint>"), "no BOM, CRLF, no trailing newline")
empty_pairs = set(re.findall(rb"<conf:(\w+)></conf:\1>", blob))
check({b"Author", b"Value", b"LastValue", b"DefaultValue", b"Unit", b"Resolution"} & set(
    re.findall(rb"<conf:(\w+) />", blob)) == set() and {b"Author", b"Value"} <= empty_pairs,
      "empty text fields written as GPA does (<x></x>)")
template_tags = [c.tag for c in ET.fromstring(next(iter(raw_dps.values())))]
check([c.tag for c in e] == template_tags, "same elements in the same order as GPA's files")
check(any(blob.count(b"<!--") == v.count(b"<!--") for v in raw_dps.values()), "comments of the template are kept")

with tempfile.TemporaryDirectory() as tmp:
    out = ed.save(str(Path(tmp, "dp.gpa")))
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(out) as b:
        check(sorted(set(b.namelist()) - set(a.namelist())) == [path] and not set(a.namelist()) - set(b.namelist())
              and all(a.read(n) == b.read(n) for n in a.namelist()),
              "saved archive: only the new file added, all other entries byte-identical")

prj = ed.project()
found = [d for d in prj.search_datapoints(name)]
check(len(found) == 1 and found[0].write_ga == ga and found[0].read_ga == ga, "find_datapoints finds it with its GA")


def bind(editor, page, key, datapoint):
    ops = [{"op": "add_node", "page": page, "type": "LogicModule.Nodes.DatapointEvent", "ref": key + "e",
            "datapoint": datapoint},
           {"op": "add_node", "page": page, "type": "LogicModule.Nodes.DatapointAction", "ref": key + "a",
            "datapoint": datapoint}]
    return ops


def text_of(n):
    return text(ET.fromstring(raw_dps[n]), "EntityName")


def findings(project, page_name):
    return [i.code for i in validate_page(project, project.find_page(page_name)) if i.code in ("E003", "W012", "W016")]


# everything in one batch: create the data point, then bind it by name and by ref on a page that runs
ed = LogicEditor(data, str(source))
ed.apply([{"op": "add_datapoint", "name": name, "ga": ga, "ref": "dp"},
          {"op": "create_page", "name": "MCP DP Test", "ref": "p"},
          *bind(ed, "p", "n", name)[:1], *bind(ed, "p", "n", "dp")[1:],
          {"op": "connect", "page": "p", "from": "ne", "to": "na", "to_port": "Input"},
          {"op": "assign_page", "page": "p"}])
prj = ed.project()
page = prj.find_page("MCP DP Test")
bound = [n.datapoint.datapoint_path for n in page.nodes.values() if n.datapoint]
check(len(bound) == 2 and len(set(bound)) == 1 and prj.datapoint(bound[0]).name == name, "both nodes use it")
check({n.name for n in page.nodes.values()} == {name}, "both nodes are named like the data point")
other = text(taken_dp := next(e for e in dps if text(e, "EntityName") != name), "EntityName")
named = LogicEditor(data, str(source))
named.apply([{"op": "add_datapoint", "name": name, "ga": ga, "ref": "dp"},
             {"op": "create_page", "name": "MCP Names", "ref": "p"},
             {"op": "add_node", "page": "p", "type": "DatapointEvent", "datapoint": "dp", "ref": "auto"},
             {"op": "add_node", "page": "p", "type": "DatapointEvent", "datapoint": "dp", "ref": "own", "name": "Mine"},
             {"op": "add_node", "page": "p", "type": "DatapointEvent", "datapoint": "dp", "ref": "none", "name": ""},
             {"op": "set_node", "page": "p", "node": "auto", "datapoint": "/" + str(
                 next(iter(n for n in raw_dps if text_of(n) == other))).split("/", 2)[2][:-4]},
             {"op": "set_node", "page": "p", "node": "own", "datapoint": "dp"}])
got = sorted(n.name for n in named.project().find_page("MCP Names").nodes.values())
check(got == sorted([other, "Mine", ""]), "name follows a new data point, a chosen or empty name is kept")
check(page.state == "active" and not findings(prj, "MCP DP Test"), f"no E003/W012/W016 {findings(prj, 'MCP DP Test')}")
errors = sum(i.severity == "error" for i in validate_project(prj))
check(errors == sum(i.severity == "error" for i in validate_project(before)), "no new errors project-wide")

with tempfile.TemporaryDirectory() as tmp:
    out = ed.save(str(Path(tmp, "edited.gpa")))
    again = Project(out.read_bytes())
    check(again.search_datapoints(name)[0].write_ga == ga and len(again.find_page("MCP DP Test").nodes) == 2
          and not findings(again, "MCP DP Test"), "reload: data point and bound nodes are there, still no findings")

    # upload dry run, no network
    upload.self_check(data)
    check(True, "self_check of the original export passes")
    plan = upload.build_upload_plan(out.read_bytes(), data)
    derived = sum(r.derived_datapoints for r in plan.reports)
    check(derived >= 1 and plan.payload != data, f"upload plan built, derived data points: {derived}")
    check(not plan.outside_logic and sum(w.startswith("new KNX data point") and name in w for w in plan.warnings) == 1,
          "the new data point may be uploaded and is named to the person who approves")
    prepared = deploy.prepare(data, Path(tmp, "backup.zip"), out.read_bytes(), False, "192.0.2.1")
    check(not prepared.problems, f"nothing stands against the upload {prepared.problems}")

    # anything but an untouched new data point stays outside what may be uploaded
    base_entries, entries = upload.Archive(data).entries, upload.Archive(out.read_bytes()).entries
    dp_path = next(n for n in entries if n not in base_entries and "/knxdatapoints/" in n)
    check(new_datapoint(base_entries, entries, dp_path) is not None, "the new data point is recognised")
    old_path = next(n for n in base_entries if "/knxdatapoints/" in n)
    check(new_datapoint(base_entries, {**entries, old_path: entries[dp_path]}, old_path) is None,
          "a changed existing data point is not accepted")


    def altered(tag, value):
        el = ET.fromstring(entries[dp_path])
        el.find(NS + tag).text = value
        return new_datapoint(base_entries, {**entries, dp_path: ET.tostring(el)}, dp_path)


    for tag, bad in (("WriteGroupAddress", "65535"), ("DataTypeKnx", "9.001"), ("ValueTypeUrn", "x"),
                     ("LogicalName", "Other"), ("EntityId", "x"), ("DisplayGroupAddress", "1")):
        check(altered(tag, bad) is None, f"new data point with altered {tag} is not accepted")
    stray = dp_path.replace("/knxdatapoints/", "/other/")
    check(new_datapoint(base_entries, {**entries, stray: entries[dp_path]}, stray) is None, "other new files are not")


def rejected(ops, label, editor=None):
    editor = editor or LogicEditor(data, str(source))
    snapshot = dict(editor.changes)
    try:
        editor.apply(ops)
        check(False, label + " (not rejected)")
    except EditError:
        check(editor.changes == snapshot, label)


unknown = next(f"31/7/{i}" for i in range(255, 0, -1) if str((31 << 11) | (7 << 8) | i) not in info_by_ga)
rejected([{"op": "add_datapoint", "name": "x", "ga": unknown}], "unknown group address without dpt")
for bad in ("1", "1.1", "DPST-1-1", "99.999"):
    rejected([{"op": "add_datapoint", "name": "x", "ga": unknown, "dpt": bad}], f"new address with dpt {bad!r}")
rejected([{"op": "add_datapoint", "name": "x", "ga": ga, "dpt": "9.001"}], "dpt that contradicts the address list")

# a new group address with a given type
fresh = LogicEditor(data, str(source))
note = fresh.apply([{"op": "add_datapoint", "name": "MCP new address", "ga": unknown, "dpt": "1.001", "ref": "n"},
                    {"op": "create_page", "name": "MCP New GA", "ref": "p"},
                    {"op": "add_node", "page": "p", "type": "DatapointEvent", "datapoint": "n"},
                    {"op": "assign_page", "page": "p"}])[0]
made = fresh.project().search_datapoints("MCP new address")
check("new group address" in note and len(made) == 1 and made[0].write_ga == unknown == made[0].read_ga,
      "new group address created and flagged in the answer")
with tempfile.TemporaryDirectory() as tmp:
    out = fresh.save(str(Path(tmp, "new_ga.gpa"))).read_bytes()
    plan = upload.build_upload_plan(out, data)
    check(not plan.outside_logic and any("NEW group address" in w and unknown in w for w in plan.warnings),
          "it may be uploaded and is named as new address before approval")
    entries = upload.Archive(out).entries
    infos_after = [n for n in entries if "/knxgroupaddressinformations/$" in n]
    original = upload.Archive(data).entries
    check(all(entries[n] == original.get(n) for n in infos_after), "address list is not changed")
rejected([{"op": "add_datapoint", "name": "y", "ga": unknown, "dpt": "1.001"}], "new address used twice", fresh)
rejected([{"op": "add_datapoint", "name": "   ", "ga": ga}], "empty name")
for bad in ("1/2", "32/0/1", "1/8/1", "1/1/256", "0/0/0", 2563, None):
    rejected([{"op": "add_datapoint", "name": "x", "ga": bad}], f"bad ga {bad!r}")
taken = next(e for e in dps if text(e, "ReadGroupAddress") not in ("", "0"))
rejected([{"op": "add_datapoint", "name": "x", "ga": ga_to_text(text(taken, "ReadGroupAddress"))}],
         "group address that already has a data point")
rejected([{"op": "add_datapoint", "name": text(taken, "EntityName").upper(), "ga": ga}], "name already used")
rejected([{"op": "add_datapoint", "name": "a b", "ga": ga}, {"op": "add_datapoint", "name": "x", "ga": ga}],
         "same group address twice in one batch")
rejected([{"op": "add_datapoint", "name": name, "ga": ga}, {"op": "create_page", "name": "", "ref": "p"}],
         "a later failing operation rolls the data point back")
done = LogicEditor(data, str(source))
done.apply([{"op": "add_datapoint", "name": name, "ga": ga}])
rejected([{"op": "add_datapoint", "name": "other", "ga": ga}], "same group address again in a second call", done)
for bad in ("a\uffffb", "a\ufffeb", "a\ud800", "a\x01b"):
    rejected([{"op": "add_datapoint", "name": bad, "ga": ga}], f"unstorable name {bad!a}")
rejected([{"op": "create_page", "name": "a\uffffb"}], "unstorable page name")
rejected([{"op": "add_datapoint", "name": name, "ga": ga, "ref": text(taken, "EntityName")}],
         "ref that would hide an existing data point")
rejected([{"op": "add_datapoint", "name": name, "ga": ga, "ref": "/x"}], "ref that looks like a path")
check(_dpt_of("DPST-1-1 DPST-1-2") == "1.001" and _dpt_of("DPT-1") == "" and _dpt_of("") == "",
      "like GPA, the first type of a list counts")
second = next((i for i in binary[1:] if free(i)), None)
if second is not None:
    rejected([{"op": "add_datapoint", "name": name.replace(" ", ""), "ga": ga_to_text(text(second, "GAValue"))}],
             "logical name already used", done)
untyped = next((i for i in infos if free(i) and not dpt_of(i)), None)
if untyped is not None:
    rejected([{"op": "add_datapoint", "name": "x", "ga": ga_to_text(text(untyped, "GAValue"))}],
             "address without sub type and without 'dpt'")


def main_only(info):
    m = re.fullmatch(r"DPT-(\d+)", (text(info, "TypeUrn").split() or [""])[0])
    return int(m[1]) if m else None


# listed without a sub type: an explicit dpt of the same main type is taken (changed in a copy of the list if needed)
from gira_logic.edit import _takes_dpt

check(_takes_dpt("DPT-9", "9.007") and _takes_dpt("", "9.007") and not _takes_dpt("DPT-9", "1.001")
      and not _takes_dpt("DPST-9-1", "9.007") and not _takes_dpt("x", "9.007"), "which dpt a listed address takes")
gname = next(n for n in names if re.search(r"/knxgroupaddressinformations/", n)
             and free(ET.fromstring(zipfile.ZipFile(source).read(n))))
ginfo = ET.fromstring(zipfile.ZipFile(source).read(gname))
with tempfile.TemporaryDirectory() as tmp:
    changed = Path(tmp, "dpt9.zip")
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(changed, "w") as b:
        for n in a.namelist():
            raw = a.read(n)
            if n == gname:
                raw = re.sub(rb"<conf:TypeUrn>[^<]*</conf:TypeUrn>|<conf:TypeUrn />",
                             b"<conf:TypeUrn>DPT-9</conf:TypeUrn>", raw)
            b.writestr(n, raw)
    cdata = changed.read_bytes()
    g9 = ga_to_text(text(ginfo, "GAValue"))
    rejected([{"op": "add_datapoint", "name": "MCP Sub", "ga": g9, "dpt": "1.001"}], "dpt of another main type",
             LogicEditor(cdata, str(changed)))
    e6 = LogicEditor(cdata, str(changed))
    m6 = e6.apply([{"op": "add_datapoint", "name": "MCP Sub", "ga": g9, "dpt": "9.007"}])[0]
    p6 = next(n for n, c in e6.changes.items() if c is not None)
    base6 = upload.Archive(cdata).entries
    new6 = new_datapoint(base6, {**base6, p6: e6.changes[p6]}, p6)
    check("gives no sub type" in m6 and text(ET.fromstring(e6.changes[p6]), "DataTypeKnx") == "9.007",
          "listed as DPT-9: 9.007 is accepted and named")
    check(new6 is not None and "no sub type" in new6, "the upload accepts it and names it")
    other6 = ET.fromstring(e6.changes[p6])
    other6.find(NS + "DataTypeKnx").text = "1.001"
    check(new_datapoint(base6, {**base6, p6: ET.tostring(other6)}, p6) is None, "a type of another main type is not")
# a type the project has no data point of: built from GPA's own type definition, no template needed
from gira_logic import dptdefs

HAVE_GPA = True
try:
    dptdefs.xml_fields("5.010")
except dptdefs.DptError as exc:
    HAVE_GPA = False
    print("SKIP the GPA installation is not readable here:", exc)
for infoo in (i for i in infos if HAVE_GPA and free(i) and dpt_of(i) and dpt_of(i) not in types):
    wanted_dpt = dpt_of(infoo)
    try:
        fields = dptdefs.xml_fields(wanted_dpt)
    except dptdefs.DptError:
        continue
    ga2 = ga_to_text(text(infoo, "GAValue"))
    ed2 = LogicEditor(data, str(source))
    msg = ed2.apply([{"op": "add_datapoint", "name": "MCP Typ " + wanted_dpt, "ga": ga2}])[0]
    p2 = next(n for n, c in ed2.changes.items() if c is not None)
    e2 = ET.fromstring(ed2.changes[p2])
    check(all(text(e2, k) == v for k, v in fields.items()) and "type definition" in msg,
          f"type {wanted_dpt} without any data point of that type: type settings come from GPA's definition")
    check([c.tag for c in e2] == template_tags, "  same elements in the same order as GPA's files")
    check(b"<conf:Format />" not in ed2.changes[p2] and b"<conf:Unit />" not in ed2.changes[p2], "  empty texts as <x></x>")
    base2 = upload.Archive(data).entries
    ent2 = {**base2, **{n: c for n, c in ed2.changes.items() if c is not None}}
    check(new_datapoint(base2, ent2, p2) is not None, "  the upload recognises it as a new data point")
    el = ET.fromstring(ed2.changes[p2])
    el.find(NS + "Max").text = "12345"
    check(new_datapoint(base2, {**ent2, p2: ET.tostring(el)}, p2) is None, "  with a changed Max it does not")
    break
else:
    print("SKIP no free group address of a type the project lacks")
untyped_new = [{"op": "add_datapoint", "name": "Neu 5.010", "ga": "31/7/250", "dpt": "5.010"}]
if HAVE_GPA and not any(ga_to_text(text(i, "GAValue")) == "31/7/250" for i in infos):
    e3 = LogicEditor(data, str(source))
    m3 = e3.apply(untyped_new)[0]
    p3 = next(n for n, c in e3.changes.items() if c is not None)
    x3 = ET.fromstring(e3.changes[p3])
    check(text(x3, "DataTypeKnx") == "5.010" and text(x3, "DataTypeKnxString") == "5.010 DPT_Value_1_Ucount"
          and text(x3, "ValueTypeUrn").endswith("valuetypes.Byte") and text(x3, "Min") == "0" and text(x3, "Max") == "255"
          and text(x3, "SizeInBit") == "8", "5.010 on a new address: whole numbers 0..255, 8 bit")
if HAVE_GPA:
    e4 = LogicEditor(data, str(source))
    page4 = next(iter(Project(data).pages.values())).name
    msgs = e4.apply([
        {"op": "add_datapoint", "name": "MCP Byte", "ga": "31/7/240", "dpt": "5.010", "ref": "b"},
        {"op": "add_datapoint", "name": "MCP Temp", "ga": "31/7/241", "dpt": "9.001", "ref": "t"},
        {"op": "add_datapoint", "name": "MCP Hum", "ga": "31/7/242", "dpt": "9.007", "ref": "h"},
        {"op": "create_page", "name": "MCP Port Test", "ref": "pp"},
        {"op": "add_node", "page": "pp", "type": "LogicModule.Nodes.DatapointEvent", "datapoint": "b", "ref": "eb"},
        {"op": "add_node", "page": "pp", "type": "LogicModule.Nodes.DatapointAction", "datapoint": "b", "ref": "ab"},
        {"op": "add_node", "page": "pp", "type": "LogicModule.Nodes.DatapointEvent", "datapoint": "h", "ref": "eh"},
        {"op": "add_node", "page": "pp", "type": "LogicModule.Nodes.DatapointEvent", "datapoint": "t", "ref": "et"}])
    with tempfile.TemporaryDirectory() as tmp:
        again = Project(e4.save(str(Path(tmp, "p.gpa"))).read_bytes())
    allnodes = list(again.find_page("MCP Port Test").nodes.values())
    nodes = {n.name: n for n in allnodes if n.type.endswith("DatapointEvent")}
    out = lambda k: nodes[k].outputs[0].port_type
    check(out("MCP Byte") == "BYTE" and out("MCP Temp") == "TEMPERATURE" and out("MCP Hum") == "FLOAT",
          f"event nodes take the port type of their data point ({[out(k) for k in ('MCP Byte', 'MCP Temp', 'MCP Hum')]})")
    check(any(i.name == "Input" and i.port_type == i.minimal_type == "BYTE" for n in allnodes
              if n.type.endswith("DatapointAction") for i in n.inputs), "action node input is BYTE for a byte data point")
rejected([{"op": "add_datapoint", "name": "x", "ga": "31/7/251", "dpt": "99.999"}], "a type that does not exist")
if HAVE_GPA:
    rejected([{"op": "add_datapoint", "name": "x", "ga": "31/7/252", "dpt": "19.001"}], "date type is not derived")
    e5 = LogicEditor(data, str(source))
    check("5.010" in e5.apply([{"op": "add_datapoint", "name": "MCP Canon", "ga": "31/7/253", "dpt": "05.010"}])[0],
          "a type written as 05.010 is taken as 5.010")
check(not HAVE_GPA or dptdefs.canonical("5.010") == "5.010" and "5.010" in dptdefs.all_types() and len(dptdefs.all_types()) > 250,
      "type catalogue covers the KNX sub types")

if HAVE_GPA:
    from gira_logic import server as _srv
    answer = _srv.t_dpt_info({"dpt": "5.010"})
    check("DPT_Value_1_Ucount" in answer and "0..255" in answer and "Byte" in answer, "dpt_info shows 5.010")
    check("DPT_Value_Temp" in _srv.t_dpt_info({"search": "Value_Temp"}), "dpt_info search")
    check("not a KNX" in _srv.t_dpt_info({"dpt": "x"}), "dpt_info rejects a malformed type")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

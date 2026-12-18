"""Offline test of gira_logic.upload (no real device is contacted, nothing is sent).

Builds a small synthetic X1 export in memory (made-up ids and names), rebuilds the logic runtime files and checks:
JSON/hash format, graph splitting and ordering, reuse of unchanged graph files, replacement of changed ones,
refusal of unsupported cases, and that send_import refuses before any network traffic (a loopback mock server
must receive nothing).

Optional: set GIRA_EXPORT_ZIP to a real X1 export to run the byte-for-byte self-check against it.
"""
import io
import json
import os
import sys
import threading
import zipfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, ".")
from gira_logic import config, upload  # noqa: E402

config.CONFIG_FILE = Path("no-such-config")  # never use a real login or fingerprint in tests
os.environ.pop("X1_CERT_SHA256", None)

P = "11111111-0000-4000-8000-000000000001"   # project
PP = "11111111-0000-4000-8000-000000000002"  # project part
DEV = "11111111-0000-4000-8000-000000000003"
SUB = "11111111-0000-4000-8000-000000000004"
CH = "11111111-0000-4000-8000-000000000005"
DP = "11111111-0000-4000-8000-000000000006"
APP = "11111111-0000-4000-8000-000000000010"
LOGIC = "11111111-0000-4000-8000-000000000011"
TILE = "11111111-0000-4000-8000-000000000012"
DRAFTS = "11111111-0000-4000-8000-000000000013"
TOC = "11111111-0000-4000-8000-000000000014"
FC_DP, FC_GATES, FC_TIMING = ("11111111-0000-4000-8000-0000000000a%d" % i for i in range(3))
PAGE, PARKED = "11111111-0000-4000-8000-000000000020", "11111111-0000-4000-8000-000000000021"
N_EVT, N_NOT, N_ACT, N_DELAY = ("11111111-0000-4000-8000-00000000003%d" % i for i in range(4))
C1, C2 = "11111111-0000-4000-8000-000000000040", "11111111-0000-4000-8000-000000000041"

HEAD = '<conf:{0} xmlns:conf="http://service.schema.gira.de/configuration">'


def ent(kind, eid, created, body=""):
    return (HEAD.format(kind) + f"<conf:EntityId>{eid}</conf:EntityId><conf:EntityName>{kind} x</conf:EntityName>"
            f"<conf:Created>{created}</conf:Created>{body}</conf:{kind}>").encode()


def node(nid, typ, fc, created, inputs, outputs):
    ins = "".join(inputs)
    outs = "".join(f'<conf:Parameter Name="{o}" />' for o in outputs)
    return ent("LogicNode", nid, created, f"<conf:Type>{typ}</conf:Type><conf:Version>1.0.0</conf:Version>"
               f"<conf:FileContainerId>{fc}</conf:FileContainerId><conf:Inputs>{ins}</conf:Inputs>"
               f"<conf:Outputs>{outs}</conf:Outputs><conf:IsConverter>False</conf:IsConverter>")


def conn(cid, created, src, sp, dst, dp):
    return ent("LogicConnection", cid, created, f"<conf:From>{src}</conf:From><conf:To>{dst}</conf:To>"
               f"<conf:FromName>{sp}</conf:FromName><conf:ToName>{dp}</conf:ToName>")


def synthetic_export(delay="00:01:00", extra=None) -> bytes:
    pr = f"projects/${P}"
    app = f"{pr}/applications/${APP}"
    lg = f"{app}/logic/${LOGIC}"
    pg = f"{lg}/logicpages/${PAGE}"
    dp_ref = f"/projectparts/${PP}/devices/${DEV}/subdevices/${SUB}/channels/${CH}/knxdatapoints/${DP}"
    dp_param = f'<conf:Parameter Type="datapoint" EntityId="{dp_ref}" Name="datapoint" />'
    t = "2026-01-01T10:00:00.{}Z".format
    e = {
        f"{pr}.xml": ent("Project", P, t("1")),
        f"{pr}/projectparts/${PP}/devices/${DEV}.xml": ent("Device", DEV, t("1"), "<conf:LogicalName>Hub</conf:LogicalName>"),
        f"{pr}/projectparts/${PP}/devices/${DEV}/subdevices/${SUB}.xml": ent("Device", SUB, t("1"), "<conf:LogicalName>HUB01</conf:LogicalName>"),
        f"{pr}/projectparts/${PP}/devices/${DEV}/subdevices/${SUB}/channels/${CH}.xml": ent("Channel", CH, t("1"), "<conf:LogicalName>Chan</conf:LogicalName>"),
        f"{pr}{dp_ref}.xml": ent("KnxDataPoint", DP, t("1"),
                                 "<conf:LogicalName>Lamp5Fa</conf:LogicalName><conf:ValueTypeUrn>de.gira.schema.valuetypes.Binary</conf:ValueTypeUrn>"
                                 "<conf:DataPointTypeUrn>de.gira.schema.datapoints.Binary</conf:DataPointTypeUrn>"
                                 "<conf:ReadOperation>true</conf:ReadOperation><conf:WriteOperation>true</conf:WriteOperation>"
                                 "<conf:EventOperation>true</conf:EventOperation><conf:Min>false</conf:Min><conf:Max>true</conf:Max>"
                                 "<conf:Unit></conf:Unit><conf:MaxLen>2147483647</conf:MaxLen>"),
        f"{app}.xml": ent("Application", APP, t("1"), "<conf:ApplicationType>Logic</conf:ApplicationType>"),
        f"{lg}.xml": ent("Logic", LOGIC, t("1")),
        f"{lg}/devicetiles/${DRAFTS}.xml": ent("DeviceTile", DRAFTS, t("1"), f"<conf:DeviceId>{upload.EMPTY_GUID}</conf:DeviceId><conf:TableOfContents>{upload.EMPTY_GUID}</conf:TableOfContents>"),
        f"{lg}/devicetiles/${TILE}.xml": ent("DeviceTile", TILE, t("2"), f"<conf:DeviceId>{DEV}</conf:DeviceId><conf:TableOfContents>{TOC}</conf:TableOfContents>"),
        f"{app}/roots/${TOC}.bin": b'{"AssemblyZips":[],"Graphs":[],"Version":"1.0.0"}',
        f"{lg}/logicpages/${PAGE}.xml": ent("Logicpage", PAGE, t("3"), f"<conf:DeviceId>{DEV}</conf:DeviceId><conf:IsActive>True</conf:IsActive>").replace(b">Logicpage x<", b">Licht &amp; &lt;Flur&gt;<"),
        f"{lg}/logicpages/${PARKED}.xml": ent("Logicpage", PARKED, t("4"), f"<conf:DeviceId>{upload.EMPTY_GUID}</conf:DeviceId><conf:IsActive>True</conf:IsActive>"),
        f"{pg}/logicnodes/${N_ACT}.xml": node(N_ACT, "Lib.DatapointAction", FC_DP, t("30"), [dp_param, '<conf:Parameter IsNull="TRUE" Name="Input" EffectivePortType="BINARY" />'], []),
        f"{pg}/logicnodes/${N_EVT}.xml": node(N_EVT, "Lib.DatapointEvent", FC_DP, t("1"), [dp_param, '<conf:Parameter IsNull="FALSE" Value="TRUE" Name="ReadOnStartup" EffectivePortType="BOOL" />'], ["Output"]),
        f"{pg}/logicnodes/${N_NOT}.xml": node(N_NOT, "Lib.NotGate", FC_GATES, t("2"), ['<conf:Parameter IsNull="TRUE" Name="Input" EffectivePortType="BINARY" />'], ["Output"]),
        f"{pg}/logicnodes/${N_DELAY}.xml": node(N_DELAY, "Lib.Delay", FC_TIMING, t("4"), ['<conf:Parameter IsNull="TRUE" Name="Input" EffectivePortType="BINARY" />', f'<conf:Parameter IsNull="FALSE" Value="{delay}" Name="Delay" EffectivePortType="TIMESPAN" />'], ["Output"]),
        f"{pg}/logicconnections/${C2}.xml": conn(C2, t("6"), N_NOT, "Output", N_ACT, "Input"),
        f"{pg}/logicconnections/${C1}.xml": conn(C1, t("5"), N_EVT, "Output", N_NOT, "Input"),
    }
    for fc, name in ((FC_DP, "Lib.Datapoint"), (FC_GATES, "Lib.Gates"), (FC_TIMING, "Lib.Timing")):
        e[f"{app}/filecontainers/${fc}.xml"] = ent("FileContainer", fc, t("1"), f"<conf:FileName>{name}</conf:FileName><conf:FileVersion>1.0.0</conf:FileVersion>")
    e.update(extra or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in e.items():
            z.writestr(k, v)
    return buf.getvalue()


def commissioned(raw: bytes) -> bytes:
    """Simulate the state after a commissioning: runtime files generated from the pages."""
    arc = upload.Archive(raw)
    dps = upload.DataPointResolver()
    upload.regenerate(arc, dps)
    return arc.to_bytes()


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok  ", msg)


def main():
    # JSON format
    check(upload.to_json({"a": [None, True, 7, "x<y>&'\"\\é"]}) == '{"a":[null,true,7,"x\\u003cy\\u003e\\u0026\\u0027\\"\\\\é"]}',
          "JavaScriptSerializer-style escaping")
    check(upload.graph_hash(b"abc") == "qZk+NkcGgWq6PiVxeFDCbJzQ2J0=", "hash is Base64(SHA-1)")

    base = commissioned(synthetic_export())
    reports = upload.self_check(base)
    check(reports[0].graphs_total == 2 and reports[0].graphs_unchanged == 2, "page splits into 2 graphs; rebuild is byte-identical")

    z = zipfile.ZipFile(io.BytesIO(base))
    toc_name = [n for n in z.namelist() if "/roots/" in n][0]
    toc = json.loads(z.read(toc_name))
    check([a["Id"] for a in toc["AssemblyZips"]] == ["Lib.Datapoint-1.0.0", "Lib.Gates-1.0.0", "Lib.Timing-1.0.0"],
          "assembly zips listed in order of first use")
    g0 = json.loads(z.read(toc_name.split("/roots/")[0] + "/" + toc["Graphs"][0]["Uri"] + ".bin"))[0]
    check([n["Id"] for n in g0["Nodes"]] == [N_EVT, N_NOT, N_ACT], "nodes in topological order")
    check(g0["Connections"][0] == {"SrcNode": "0", "SrcPort": "Output", "TgtNode": "1", "TgtPort": "Input"},
          "connections use node indices, ordered by creation time")
    check(g0["PageName"] == "Licht & <Flur>" and g0["Nodes"][0]["Config"]["ReadOnStartup"] == "True",
          "page name kept, TRUE -> True")
    dp = g0["Nodes"][0]["Config"]["datapoint"]
    check(dp["Address"] == "urn:gds:dp:Hub.HUB01:Chan:Lamp5Fa" and dp["AccessType"] == 7
          and dp["Metadata"] == {"MinValue": "False", "MaxValue": "True", "MaxLength": "2147483647", "ReadOnStart": "false"},
          "data point derived from XML")
    check(all(PARKED not in json.dumps(g) for g in toc["Graphs"]), "parked page not commissioned")

    # edit one parameter: only the delay graph is replaced
    edited = synthetic_export(delay="00:02:00")
    arc = upload.Archive(base)
    for k, v in upload.Archive(edited).entries.items():
        if "/logicnodes/" in k:
            arc.entries[k] = v
    plan = upload.build_upload_plan(arc.to_bytes(), base)
    r = plan.reports[0]
    check(r.graphs_unchanged == 1 and len(r.graph_files_added) == 1 and len(r.graph_files_removed) == 1 and r.toc_changed,
          "changed page part gets a new graph file, the old one is removed")
    check(plan.method == "POST" and plan.url.endswith("/service/configuration/operations/import")
          and "appDataReset" not in plan.url and plan.headers["Authorization"] == "Basic <redacted>",
          "dry-run request description (no appDataReset, credential redacted)")

    # a node bound to another data point must get that data point, not the object of the old graph
    dp2 = DP[:-1] + "7"
    folder = f"projects/${P}/projectparts/${PP}/devices/${DEV}/subdevices/${SUB}/channels/${CH}/knxdatapoints"
    arc = upload.Archive(base)
    arc.entries[f"{folder}/${dp2}.xml"] = arc.entries[f"{folder}/${DP}.xml"].replace(DP.encode(), dp2.encode()) \
        .replace(b"Lamp5Fa", b"Lamp6Fb")
    for k in list(arc.entries):
        if k.endswith(N_ACT + ".xml"):
            arc.entries[k] = arc.entries[k].replace(DP.encode(), dp2.encode())
    out = upload.Archive(upload.build_upload_plan(arc.to_bytes(), base).payload)
    graphs = b"".join(v for k, v in out.entries.items() if "/files/" in k)
    check(b"Lamp6Fb" in graphs, "a changed data point binding reaches the runtime graph")

    bad = upload.Archive(base)
    for k in list(bad.entries):
        if k.endswith(N_DELAY + ".xml"):
            bad.entries[k] = bad.entries[k].replace(b'Value="00:01:00"', b'Value="soon"')
    try:
        upload.build_upload_plan(bad.to_bytes(), base)
        check(False, "unparseable value refused")
    except upload.UploadError:
        check(True, "unparseable value refused")
    try:
        upload.send_import("https://x1.invalid:4433/x", base, "user", "not-a-real-password", upload.CONFIRM_PHRASE)
        check(False, "no send without fingerprint")
    except upload.UploadError:
        check(True, "no send over https without a certificate fingerprint")

    # refusals
    tied = synthetic_export()
    tied_arc = upload.Archive(tied)
    for k in tied_arc.entries:
        if k.endswith(N_NOT + ".xml"):
            tied_arc.entries[k] = tied_arc.entries[k].replace(b"10:00:00.2Z", b"10:00:00.1Z")
    try:
        commissioned(tied_arc.to_bytes())
        check(False, "tied timestamps refused")
    except NotImplementedError:
        check(True, "tied timestamps refused (order unknown)")
    C3 = "11111111-0000-4000-8000-000000000042"
    cyc = synthetic_export(extra={f"projects/${P}/applications/${APP}/logic/${LOGIC}/logicpages/${PAGE}/logicconnections/${C3}.xml":
                                  conn(C3, "2026-01-01T10:00:00.7Z", N_NOT, "Output", N_NOT, "Input")})
    try:
        commissioned(cyc)
        check(False, "cycle refused")
    except upload.UploadError:
        check(True, "cycle refused")

    # sending is disabled: nothing reaches a loopback mock server
    hits = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hits.append(self.path)
            self.send_response(500)
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        upload.send_import(f"http://127.0.0.1:{srv.server_port}/x", plan.payload, "user", "not-a-real-password", "ja")
        check(False, "send refused")
    except PermissionError:
        check(not hits, "send_import refuses without the confirmation phrase; mock server got no request")
    finally:
        srv.shutdown()

    real = os.environ.get("GIRA_EXPORT_ZIP")
    if real:
        rep = upload.self_check(open(real, "rb").read())
        check(all(x.graphs_unchanged == x.graphs_total for x in rep), f"real export reproduced byte for byte ({rep[0].graphs_total} graphs)")
    print("all upload tests passed")


if __name__ == "__main__":
    main()

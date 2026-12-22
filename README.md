# gira-gpa-mcp — logic analysis, editing and live checks for Gira X1 / GPA projects

> **Inoffizielles Projekt, Nutzung auf eigenes Risiko.** Dieses Projekt steht in keiner Verbindung zu Gira und wird von Gira weder unterstützt noch geprüft. "Gira", "Gira X1" und "Gira Project Assistant" sind Marken ihrer Inhaber. Dateiformat und Schnittstellen wurden durch Analyse ermittelt, sind nicht offiziell dokumentiert und können sich mit jedem Update ändern. Die Prüfergebnisse können falsch oder unvollständig sein und ersetzen keine Prüfung durch eine Elektrofachkraft. **Der experimentelle Upload schreibt direkt auf deine Anlage.** Er kann Logik, Alarm-, Wasser- oder Heizfunktionen und Anmeldungen außer Betrieb setzen. Benutze ihn nur mit einem aktuellen GPA-Projekt als Rückweg. Es wird keine Gewähr übernommen.

MCP server (Python 3.10+, **no third-party dependencies**) that lets an AI assistant read, understand and check
the logic pages of a Gira Project Assistant project or of the project running on a Gira X1.

What it does, and what it writes:

| Part | Writes? |
|---|---|
| MCP server: analysis, editing, live reading | **Does not write to the X1** and never changes an existing file; edits go to a new file |
| MCP tools `x1_upload` / `x1_upload_confirm` | **Write to the X1**; the agent is told to send only with your explicit approval |
| `x1_upload.py` (separate script, not an MCP tool) | **Writes to the X1**, only interactively in a terminal after two typed confirmations |

Users, passwords and access rights in the project are not parsed.

## Tested versions

These are the versions the project was actually run against. Other versions may work but are untested.

| Component | Version | What was tested |
|---|---|---|
| Gira X1 firmware | 2.8.874.0 | export, live reading of the logic page, upload (see "Direct upload") |
| Gira Project Assistant | 6.0.0.9058 | format and node semantics analysed; X1 export (project version 6.0.0, data model 51.0) loads and validates |
| Older project file | version 5.0.1, data model 38.0 | a `.gpa` file loads and validates |
| Node library `LogicModule.Nodes` | 1.2.107 | basis of the behaviour assumed by rules such as `W017` |
| Python | 3.10 (Windows 11) | server and tests |

Export, the live tools for the logic page and the upload were run against one real X1 with this firmware. The other
`x1_read` commands were not tried there. GPA 5.2 was not analysed, and no other devices (for example HomeServer or One
Server) were tried.

## Tools

| Tool | Purpose |
|---|---|
| `load_project` | `source="x1"` (live export via GET) or a path to a `.gpa` / export ZIP |
| `list_logic_pages` | Pages with node/connection counts and active state |
| `describe_logic_page` | Nodes (type, name, bound data point incl. KNX group address and R/W/E), parameters, connections |
| `validate_logic` | Static checks, whole project or one page (see codes below) |
| `find_datapoints` | Search KNX/internal data points by name |
| `datapoint_usage` | Which pages read/write a data point |
| `list_node_types` | Building blocks used, with ports |
| `list_node_libraries` | Node libraries (built-in and custom) with version and usage |
| `list_group_addresses` | **E2E join table**: every KNX group address the logic touches, who sends on it, what it triggers (`format=json` for machines) |
| `trace_group_address` | What a telegram on a GA causes (`direction=from`, follows re-triggered pages up to `depth` hops) or what makes the logic send on it (`direction=to`) |
| `page_graph_mermaid` | Mermaid flowchart of a page |
| `edit_logic` | Create, copy, change or delete logic pages, nodes and connections, and add KNX data points (in memory, all-or-nothing) |
| `save_project` | Write the edited project to a new `.gpa` / `.zip`; never overwrites |

## Editing logic (experimental)

> GPA 6.0.0.9058 opened a saved test file (from a version 5.0.1 project, one small new page with three nodes) and
> showed the page correctly. Commissioning an edited file, and larger or other kinds of edits, are **not tested**.
> Check every saved file in GPA before you commission anything, and keep a backup of your project.

Workflow: `load_project` with your **current** `.gpa` (saved from GPA), `edit_logic`, `save_project`, then open the new
file in GPA, review and commission it there. Commissioning an outdated file replaces newer logic on the X1.

* `add_datapoint{name, ga, ref?, dpt?}` creates a KNX data point. A group address in the project's group address
  list (imported from ETS with GPA) takes its type from the sub type there (`DPST-1-1`). If the list only has a main type (`DPT-9`) or no
  type, give `dpt` (like `9.007`); it must fit the main type, and the result and the upload approval say so. A **new** address that is not in the list
  needs `dpt` (like `1.001`), as when typing it into GPA by hand: no KNX device reacts to it until it is linked in
  ETS, and a clash with an address only ETS knows cannot be detected. The list itself is not changed.
  Read, write and event are on, as GPA sets them. The type settings (value type, range, unit, size, name) are copied
  from a data point of the same type if the project has one. Otherwise they are **derived the way GPA derives them**,
  from three files of the local GPA installation (a slim facts-only table generated from them is bundled, see below):
  `Knx2GdsTypeMapping.xml` (range, unit, URN; a sub type without its own entry takes its main type's), `knx_master.xml`
  (names, size) and the `definitions.xml` of a device package under `ProgramData\Gira\Gira Project Assistant\
  MetaDataPackages` (value type per URN). That covers about 300 types, e.g. `5.010` is a byte, range 0..255,
  8 bit. Checked against all 241 KNX data points of one project: every field matches (one `2.001` data point made by
  GPA differs: GPA stored it as binary, its mapping says byte). A few types cannot be derived (date `11.x`, whose
  range GPA does not list) and are refused with a message. `dpt_info` shows what GPA stores for a type.
  The tables are read from the GPA installation if it is there, else from a file named by `GIRA_DPT_TABLE` (or
  `~/.gira-dpt-types.json`; write one with `python -m gira_logic.dptdefs --export FILE` where GPA is installed), else
  from `gira_logic/dpt_table.json`, which ships with this project and works on any host. That bundled table holds
  facts only (DPT number, technical name, size, data point URN, value type, range, unit), no descriptive texts; the
  mapping values originate from Gira Project Assistant's type mapping and the names and sizes from the KNX
  Association's data point type list (as in ETS). It was generated with `--export-slim`. A type created
  this way is checked at upload time against the same definition. GPA opened and listed such data points
  (see the test script), but **the X1's reaction is not tested** for types the project did not have. A group address, name or logical name that is already used is refused. GPA opened
  a file with one such binary data point and showed it and the node bound to it correctly; commissioning it and the
  direct upload to an X1 are **not tested**. GPA limits the number of data points by device and licence; this
  operation does not check that limit.
* A node added with a data point is named like the data point unless you give a `name`, as is usual in GPA projects.
* The direct upload sends such new data points along with the logic and names each of them before you approve.
  Changes to existing data points or anything else outside the logic are still refused.
* Converter blocks on an output (inverter, send-by-change, type converter) are read and shown, but can only be
  added or removed in GPA.
* New and copied pages are **parked** (assigned to no device, so they do not run) until `assign_page`.
* New nodes are cloned from a node of the same type in the project; types the project does not use yet cannot be
  added. Cloned parameters keep the template's values unless you set them.
* The saved file is a full copy of the project, including any passwords stored in it.

Test: `python test_edit.py <project.gpa>`.

### End-to-end with a KNX bus MCP

The join key is the 3-level group address `main/middle/sub`. Typical flow: the bus tool reports a telegram or
state on `1/2/3`; `trace_group_address` shows which logic pages it triggers and on which group addresses the
logic answers; the bus tool then verifies those telegrams. Direction semantics are inferred from the GPA field
names (Action sends on the *write* GA; Event listens on *read*/*listener* GAs) and should be confirmed with live
traffic. **Traces are structural**: they follow every wire and do not evaluate conditions, thresholds, delays or
formulas, so they show what *can* happen, not what *will*.

### Which pages really run

A logic page runs on the X1 only if it is **assigned to a device** (`DeviceId` is not all zeros) and `IsActive`
is true. GPA creates the logic graphs for commissioning only for pages with `DeviceId == device`
(`LogicModuleCommissioningPlugin`). Pages with an all-zero `DeviceId` are parked in GPA's "no device" area:
they are shown as `UNASSIGNED`, are ignored by the cross-page checks, the group-address table and the traces,
and get only the note `I009` (plus structural errors) in project-wide validation. Validate such a page by id
to lint it completely. Old/alternative versions of a logic are typically parked this way.

### Check codes

Errors: `E001` dangling connection · `E002` unknown port · `E003` missing data point · `E004` missing node library ·
`E005` duplicate connection id · `E006` feedback loop inside a page (GPA cannot commission it) · `E007` data point
node unbound · `E008` converter block attached to nothing.

As GPA's own check (rules taken from its code): `E009` input not connected (even if it has a value) · `E010` parameter not set ·
`E011` line on a hidden port · `E012` incompatible port types (GPA's type tree). **Not covered:** the checks built into the
single building blocks, value ranges, device memory limits and whether a node library is outdated.

Warnings: `W001`/`W002` IsConnected flag mismatch · `W003` write to non-writable data point · `W005` isolated node · `W008` loop across data points/pages ·
`W010` wired input hidden by InputCount ·
`W012` node port type vs data point value type ·
`W013` dead branch (fed node whose output is unused) · `W014` node drives others but is never triggered ·
`W015` bound data point is disabled · `W016` KNX data point without any group address · `W017` switch data point fed only by edge-detector outputs
(`RisingEdge`/`FallingEdge` emit TRUE only, verified in the decompiled node library), so the logic can never write FALSE.

Info: `I001`–`I009` (page without device, empty/inactive page, type change inside a family, several active writers, fan-in, a data point
that is read and written back through the logic …).

Calibration: the rules were tuned on a real X1 project (31 pages, 844 nodes, 925 connections) and a second small
project so they report no errors on pages that run. Several sources feeding one input is legal in GPA
(only `I007`). The upload refuses errors the device's project does not already have.

Tests: `negative_test.py` (E001–E004) and `negative_test_rules2.py` (E009, E012, W012–W015) break a copy on purpose
and assert that the finding appears. `test_gpa_rules.py` covers GPA's port errors, the optional restart inputs of new
nodes and that an upload with new errors is refused.

## Documentation of building blocks

`node_docs` returns what the node packages inside the project say about each block, third-party ones included: short
text, author, version, licence, the help page as plain text and its web links (not fetched). For Gira's own blocks it
reads the help installed with GPA (`GIRA_HELP_DIR` overrides the folder). `describe_logic_page` adds the short texts of
the third-party blocks on a page. These texts are written by others; the tool marks them as information, not
instructions.

## Live access to the X1 (read-only)

The X1 web UI has a **Logic** page (`/logic`). While it is open it sends `POST /webservice` with the command
`getLogicEnginePage` every 5 s (skipped while the previous request is still running). The answer is a UI content tree:
general status, node packages and one panel per logic page with every node's last execution time, current input and
output values and connections. It can be about 1 MB. `gira_logic/livepage.py` parses it.

| Tool | What it does |
|---|---|
| `x1_logic_status` | overview per page, or per node: last execution, values, connections; `since` marks what ran |
| `x1_logic_watch` | polls (at most every 5 s, up to 300 s) and reports which nodes ran / which values changed |
| `x1_logic_verify` | compares the running logic with the loaded project: pages, nodes, versions, wires, fixed inputs |
| `x1_logic_page` | the page as text or JSON (`raw=true`), optionally one `page` |
| `x1_read` | one allow-listed read command (`getDeviceInfo`, `GetDiagnosticDeviceList`, ...) |

What it can prove: the engine has these pages and nodes loaded since "configuration loaded"; a node was processed at
the shown time; a port has that value now. What it cannot: that a telegram reached the bus, that an output changed, or
anything about earlier executions and short pulses between two polls. Parameters and data point bindings are not on the
page. Two nodes with the same name on a page can only be told apart by their order.

Keys, tokens and passwords in values are masked (best effort). Login follows the web UI (`getPasswordSalt` then
`doAuthenticateSession` with a salted SHA-256 token, this web login never sends the password itself). Export and upload use HTTP Basic authentication, so there the password goes over the TLS connection; pin the certificate. Env: `X1_HOST`, `X1_PASS`,
and `X1_USER` only if user management is on (default user `device`). Only commands on an allow-list are sent;
`restartLogicEngine`, `DiagnosticSetValue`, every `set*` command, `factoryReset` and `doFirmwareUpdate` are refused in
code (`gira_logic/live.py`). The GDS WebSocket API (`wss://<x1>:4432/gds/api`) is not implemented yet.

Tests (local mocks, synthetic data): `test_live.py`, `test_livepage.py`.

## Direct upload without GPA (experimental, at your own risk)

`x1_upload.py` sends a project to the X1 the way GPA does (`POST /configuration/operations/import`). Before that it
builds the runtime files the logic engine reads, after checking that it can reproduce those of the unchanged project
byte for byte, and saves a backup of the current project next to the repository folder (`../backups`).

It refuses to send

* without the pinned certificate (`cert_sha256` in `~/.gira-x1.conf` or `X1_CERT_SHA256`),
* an edited file that did not start from what the X1 runs right now (`save_project` records that state in the file),
* a file that changes anything besides logic, or a backup of another project,
* fixed parameter values the port type cannot take.

**Through MCP, from anywhere and with any client.** `x1_upload` backs up the device, runs the checks above and
reports what would change; `x1_upload_confirm` sends that prepared upload. A prepared upload is sent at most once,
expires after 10 minutes, and there is no override.

**There is no technical approval step.** The tool description tells the agent to send only after you have explicitly
approved, and marks the tool as destructive so that clients can ask you; whether they do depends on the client and
its permission settings. An agent that ignores this, or is tricked by text it read, can write to your X1. Do not
allow `x1_upload_confirm` to run without asking. Tested against a fake X1 only.

In the terminal, `--force` overrides the second and third point after one more typed confirmation. These checks are covered by tests
against a local mock only, not yet on a real device.

Tested on one X1 (firmware 2.8.874.0), twice:

1. the unchanged project: accepted (HTTP 200), export afterwards identical;
2. one new active page with two OR gates and no data points: loaded by the engine without a restart.

**Not tested:** data point nodes, changed or deleted nodes and pages, whether edited logic switches correctly,
`--restore`, and what the next commissioning from GPA does with changes it does not know about (it may overwrite
them). GPA's other commissioning steps are not performed.

```powershell
python x1_upload.py                      # unchanged project (first test on your device)
python x1_upload.py edited.zip           # edited export (load_project "x1", edit_logic, save_project)
python x1_upload.py --restore backup.zip # send a saved backup (untested)
```

## Use

Claude Code:

```powershell
claude mcp add gira-logic --env X1_HOST=<x1-ip> --env X1_USER=<user> --env X1_PASS=<password> -- python C:\path\to\gira-gpa-mcp\run_server.py
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "gira-logic": {
      "command": "python",
      "args": ["C:\\path\\to\\gira-gpa-mcp\\run_server.py"],
      "env": { "X1_HOST": "<x1-ip>", "X1_USER": "...", "X1_PASS": "...", "X1_CERT_SHA256": "..." }
    }
  }
}
```

The X1 variables are only needed for access to the X1; for files they can be omitted. **Without a certificate fingerprint (`X1_CERT_SHA256` or `cert_sha256`) the device is not authenticated** and the login could go to whoever answers at that address. Instead of variables you can
put the login into `~/.gira-x1.conf` (plain text, one `key=value` per line: `host`, `user`, `password`, `cert_sha256`,
optionally `export_user` / `export_password`). With `cert_sha256` set, only that certificate is accepted.
`python x1_logic.py --setup` creates the file; `python x1_logic.py` prints the logic page.
Optional: `GIRA_CACHE_DIR` stores the downloaded export as `x1_export.zip` (each download overwrites the file; it contains the whole project).

Test without a client: `python smoke_test.py <export.zip>`.

## Format notes (reverse engineered, not officially documented by Gira)

* A `.gpa` / the X1 export is a ZIP; entities are XML (`conf:` namespace `http://service.schema.gira.de/configuration`).
* Logic lives under `projects/$<id>/applications/$<app>/logic/$<id>/logicpages/$<page>.xml` with children
  `…/$<page>/logicnodes/$<node>.xml` and `…/logicconnections/$<conn>.xml`; there is no central index.
* Data point bindings are node parameters `Type="datapoint" EntityId="/projectparts/…/knxdatapoints/$<id>"`.
* X1 export: `GET https://<ip>:4433/service/configuration/operations/export` with HTTP Basic auth
  (service URL announced via SSDP as `CONFIGURATIONSERVICEURI`).

## License

MIT, see [LICENSE](LICENSE).

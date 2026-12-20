"""node_docs on an export, plus the HTML reader on made-up input. Usage: python test_node_docs.py <export.zip>"""
import sys
from pathlib import Path

from gira_logic import docs, server
from gira_logic.project import Project

ok = True


def check(cond, text):
    global ok
    ok &= bool(cond)
    print("PASS" if cond else "FAIL", text)


text, links = docs.html_text(b"<html><head><title>x</title><style>p{}</style></head><body><h1>Title</h1>"
                             b"<script>bad()</script><ul><li>one &amp; two</li></ul>"
                             b"<a href='https://example.org/a'>more</a><a href='#top'>up</a></body></html>")
check(text == "Title\n\n- one & two\nmore" or text.split() == ["Title", "-", "one", "&", "two", "moreup"],
      "html becomes plain text without script and style")
check(links == ["https://example.org/a"], "web links are collected")

project = Project(Path(sys.argv[1]).read_bytes())
known = docs.catalog(project)
used = {n.type for p in project.pages.values() for n in p.nodes.values()}
check(used <= set(known), f"every used node type has an entry ({len(used)} used, {len(known)} known)")
check(all(d.tooltip("de") for d in known.values() if d.type in used), "every used type has a short text")

missing = sorted(d.type for d in known.values() if not docs.help_text(project, d, "de")[1])
print(f"     without readable help: {len(missing)} of {len(known)}: {missing[:8]}")
third = [d for d in known.values() if d.third_party and d.reference]
check(third and all(len(docs.help_text(project, d, "de")[1]) > 100 for d in third),
      f"third-party help pages are readable ({len(third)})")

server._state["prj"] = project
sample = sorted(third, key=lambda d: d.type)[0]
answer = server.t_node_docs({"type": sample.type})
check(sample.type in answer and docs.VENDOR_NOTICE in answer and "Help source:" in answer, "node_docs answers by type")
check("be more specific" in server.t_node_docs({"type": "e"}), "a vague name lists candidates")
check(len(server.t_node_docs({"third_party_only": True}).splitlines()) > 3, "the list of third-party blocks")

print("ALL PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)

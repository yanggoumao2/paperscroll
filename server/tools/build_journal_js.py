"""Write the journal / conference part of web/categories.js from server/paperscroll/journals.json:
the "期刊 · <field>" groups of the category picker and window.SOURCE_FIELD_EXTRA (what each field preset adds).
Run after build_journals.py:  .venv\\Scripts\\python.exe tools\\build_journal_js.py"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "web" / "categories.js"


def main():
    journals = json.loads((ROOT / "server" / "paperscroll" / "journals.json").read_text("utf-8"))
    s = JS.read_text("utf-8")
    fields = re.findall(r'\{ name: "([^"]+)"', s)           # the field presets, in their order
    lines = s.split("\n")

    # 1. the picker groups: drop the old journal groups, write one per field (conferences first, then journals)
    lines = [l for l in lines if not re.match(r'\s*\{"zh": "期刊', l)]
    groups = []
    for f in fields:
        js = [j for j in journals if f in j["fields"]]
        if not js:
            continue
        js.sort(key=lambda j: j.get("type") != "conference")
        has_conf = any(j.get("type") == "conference" for j in js)
        items = [[f"journal.{j['id']}", "Conference" if j.get("type") == "conference" else "", j["name"]] for j in js]
        groups.append('  {"zh": "' + ("会议与期刊 · " if has_conf else "期刊 · ") + f + '", "en": "' +
                      ("Conferences & journals" if has_conf else "Journals") + '", "items": ' + json.dumps(items, ensure_ascii=False) + "}")
    end = max(i for i, l in enumerate(lines) if l.strip() == ");")   # the end of window.ARXIV_CATS.push(
    k = end - 1
    if not lines[k].rstrip().endswith(","):
        lines[k] = lines[k].rstrip() + ","
    lines[end:end] = [g + ("," if i < len(groups) - 1 else "") for i, g in enumerate(groups)]

    # 2. SOURCE_FIELD_EXTRA: keep bioRxiv / medRxiv entries, replace the journal ones
    i = next(i for i, l in enumerate(lines) if l.startswith("window.SOURCE_FIELD_EXTRA = "))
    extra = json.loads(lines[i][len("window.SOURCE_FIELD_EXTRA = "):].rstrip().rstrip(";"))
    new = {}
    for f in fields:
        keep = [c for c in extra.get(f, []) if c and not c.startswith("journal.")]
        js = [f"journal.{j['id']}" for j in journals if f in j["fields"]]
        if js or keep:
            new[f] = js + keep
    lines[i] = "window.SOURCE_FIELD_EXTRA = " + json.dumps(new, ensure_ascii=False) + ";"
    JS.write_text("\n".join(lines), "utf-8")
    print(len(groups), "groups,", sum(len(v) for v in new.values()), "field extras ->", JS)


if __name__ == "__main__":
    main()

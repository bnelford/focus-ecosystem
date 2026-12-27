#!/usr/bin/env python3
"""Build docs/data/columns.json, the data behind docs/focus-columns.html.

Reads every column definition from a release tag of the official FOCUS_Spec repo. The text is the
specification's own; only the format changes, from Markdown to HTML. Links to other columns point at
their entry on the search page, and links to the rest of the specification become plain text.

Usage:
    python3 scripts/build_columns.py          # rebuild for the version already in columns.json
    python3 scripts/build_columns.py v1.6     # move to another release tag

Stops with an error if a column does not have the expected sections, or if an entry in the hand-kept
docs/data/column-synonyms.json names a column or value that is not in the release. Standard library only.
"""
from __future__ import annotations

import html
import io
import json
import re
import sys
import tarfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "columns.json"
SYNONYMS = ROOT / "docs" / "data" / "column-synonyms.json"
REPO = "FinOps-Open-Cost-and-Usage-Spec/FOCUS_Spec"
SITE = "https://focus.finops.org/docs/specification"

COLUMN_RE = re.compile(r"specification/datasets/([^/]+)/columns/[^/]+\.md")
DATASET_RE = re.compile(r"specification/datasets/([^/]+)/dataset\.md")
# Sections shown as facts in the entry header, not as body text.
META = {"Column ID", "Display Name", "Description", "Content Constraints", "Version Introduced"}
CONSTRAINTS = {
    "column type": "type", "feature level": "level", "allows nulls": "nulls", "data type": "dataType",
    "value format": "format", "number range": "range", "operating model conditions": "conditions",
    "├─ must": "conditionsMust", "└─ should": "conditionsShould",
}
IGNORED_CONSTRAINTS = {"constraint", "dataset", "object"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def read_release(tag: str) -> dict[str, str]:
    url = f"https://codeload.github.com/{REPO}/tar.gz/refs/tags/{tag}"
    with urlopen(Request(url, headers={"User-Agent": "build_columns.py"}), timeout=60) as r:
        archive = tarfile.open(fileobj=io.BytesIO(r.read()), mode="r:gz")
    files = {}
    for member in archive:
        path = member.name.partition("/")[2]
        if member.isfile() and (COLUMN_RE.fullmatch(path) or DATASET_RE.fullmatch(path)):
            files[path] = archive.extractfile(member).read().decode("utf-8").replace("\r\n", "\n")
    return files


# ---------- Markdown, limited to what the column files use ----------

class Markdown:
    def __init__(self, links: dict[str, str]):
        self.links = links  # "costandusage.servicecategory" -> page hash

    def link(self, m: re.Match) -> str:
        text, target = m.group(1), html.unescape(m.group(2))
        if target.startswith("#datamodel."):
            page_hash = self.links.get(target[len("#datamodel."):])
            return f'<a href="{html.escape(page_hash)}">{text}</a>' if page_hash else text
        if target.startswith("https://"):
            return f'<a href="{html.escape(target)}">{text}</a>'
        return text

    def inline(self, text: str) -> str:
        held: list[str] = []

        def hold(value: str) -> str:
            held.append(value)
            return f"\x00{len(held) - 1}\x00"

        text = re.sub(r"`([^`]+)`", lambda m: hold(f"<code>{html.escape(m.group(1))}</code>"), text)
        text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!<>|~])", lambda m: hold(html.escape(m.group(1))), text)
        text = re.sub(r"</?sup>|<br ?/?>", lambda m: hold(m.group(0)), text)
        text = html.escape(text)
        text = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", self.link, text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"\*(?!\s)(.+?)(?<!\s)\*", r"<em>\1</em>", text)
        while "\x00" in text:
            text = re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], text)
        return text

    def table(self, rows: list[str]) -> str:
        cells = [[c.strip() for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))] for r in rows]
        head = "".join(f'<th scope="col">{self.inline(c)}</th>' for c in cells[0])
        body = "".join("<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>" for r in cells[2:])
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    def list(self, lines: list[str]) -> str:
        """Nest items by indentation. A line without a marker continues the item above it."""
        items: list[list] = []  # [indent, tag, text]
        for line in lines:
            m = re.match(r"( *)([*+-]|\d+\.) +(.*)", line)
            if m:
                items.append([len(m.group(1)), "ol" if m.group(2)[0].isdigit() else "ul", m.group(3)])
            else:
                items[-1][2] += " " + line.strip()
        out, stack = [], []
        for indent, tag, text in items:
            while stack and stack[-1][0] > indent:
                out.append(f"</li></{stack.pop()[1]}>")
            if stack and stack[-1][0] == indent:
                out.append("</li>")
            else:
                stack.append((indent, tag))
                out.append(f"<{tag}>")
            out.append(f"<li>{self.inline(text)}")
        while stack:
            out.append(f"</li></{stack.pop()[1]}>")
        return "".join(out)

    def blocks(self, text: str) -> str:
        out, lines, i = [], text.strip("\n").split("\n"), 0

        def take(pattern: str) -> list[str]:
            nonlocal i
            start = i
            while i < len(lines) and re.match(pattern, lines[i]):
                i += 1
            return lines[start:i]

        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
            elif m := re.fullmatch(r'<div class="h7-nonindex">(.*)</div>\s*', line):
                out.append(f"<h6>{self.inline(m.group(1))}</h6>")
                i += 1
            elif re.match(r"\s*```", line):
                pad = len(line) - len(line.lstrip())
                i += 1
                code = take(r"(?!\s*```)")
                i += 1
                out.append("<pre><code>" + html.escape("\n".join(c[pad:] for c in code)) + "</code></pre>")
            elif m := re.match(r"(#{3,6}) +(.*)", line):
                # The page puts each section under an h4, so its subsections start at h5.
                level = min(len(m.group(1)) + 2, 6)
                out.append(f"<h{level}>{self.inline(m.group(2))}</h{level}>")
                i += 1
            elif line.startswith("|"):
                out.append(self.table(take(r"\|")))
            elif line.startswith(">"):
                quoted = "\n".join(re.sub(r"^> ?", "", q) for q in take(r">"))
                out.append(f"<blockquote>{self.blocks(quoted)}</blockquote>")
            elif re.match(r" *([*+-]|\d+\.) ", line):
                item_lines = []
                while i < len(lines):
                    if re.match(r" *([*+-]|\d+\.) |\s+\S", lines[i]) and not re.match(r"\s*```", lines[i]):
                        item_lines.append(lines[i])
                    elif lines[i].strip() or i + 1 >= len(lines) or not re.match(r" *([*+-]|\d+\.) ", lines[i + 1]):
                        break
                    i += 1
                out.append(self.list(item_lines))
            else:
                para = [line.strip()]
                i += 1
                para += [p.strip() for p in take(r"(?!\s*$|\||>|#{3,6} |\s*```| *([*+-]|\d+\.) |<div)")]
                out.append(f"<p>{self.inline(' '.join(para))}</p>")
        return "".join(out)


# ---------- Columns ----------

def sections(text: str) -> tuple[str, dict[str, str]]:
    """Return the text before the first heading 2, and each heading 2 with its body."""
    parts = re.split(r"^## +(.+?) *$", re.sub(r"\A\s*# .*\n", "", text), flags=re.M)
    return parts[0].strip(), {parts[n]: parts[n + 1].strip() for n in range(1, len(parts), 2)}


def constraints(path: str, table: str, md: Markdown) -> dict[str, str]:
    facts = {}
    for row in re.findall(r"^\|(.*)\|\s*$", table, re.M):
        name, value = (c.strip() for c in row.split("|", 1))
        key = name.lower()
        if key in IGNORED_CONSTRAINTS or key.startswith(":-"):
            continue
        if key not in CONSTRAINTS:
            raise SystemExit(f"error: {path}: unknown constraint {name!r}")
        value = re.sub(r"<[^>]+>", "", md.inline(value)) if value else ""
        if value:
            facts[CONSTRAINTS[key]] = html.unescape(value)
    missing = {"type", "level", "nulls", "dataType", "format"} - facts.keys()
    if missing:
        raise SystemExit(f"error: {path}: missing constraints {sorted(missing)}")
    return facts


def introduced(path: str, text: str) -> dict[str, str]:
    """Preview columns say "Preview: 1.5". Some entries add a sentence after the version."""
    m = re.fullmatch(r"(?:Preview: )?(\d+\.\d+(?:-preview)?)\s*(.*)", text, re.S)
    if not m:
        raise SystemExit(f"error: {path}: unexpected version introduced {text!r}")
    return {"since": m.group(1), **({"sinceNote": " ".join(m.group(2).split())} if m.group(2) else {})}


def build(tag: str) -> dict:
    files = read_release(tag)
    datasets, parsed, links = {}, [], {}
    for path, text in sorted(files.items()):
        if m := DATASET_RE.fullmatch(path):
            name = re.search(r"^# (.+)$", text, re.M).group(1).strip()
            datasets[m.group(1)] = {"id": slug(name), "name": name}
            if re.search(r"^> \*\*Preview:", text, re.M):
                datasets[m.group(1)]["preview"] = True
    for path, text in sorted(files.items()):
        if m := COLUMN_RE.fullmatch(path):
            intro, secs = sections(text)
            if missing := META - secs.keys():
                raise SystemExit(f"error: {path}: missing sections {sorted(missing)}")
            ds = datasets[m.group(1)]
            parsed.append((path, ds, intro, secs))
            key = f"{m.group(1)}.{Path(path).stem}".replace("_", "")
            links[key] = f"#col={secs['Column ID']}&ds={ds['id']}"
            links[m.group(1).replace("_", "")] = f"#ds={ds['id']}"
    if not parsed:
        raise SystemExit(f"error: no column files found at {tag}")

    md, columns = Markdown(links), []
    version = tag.removeprefix("v").replace(".", "-")
    for path, ds, intro, secs in parsed:
        body = [["About", md.blocks(intro)]] if intro else []
        body += [[name, md.blocks(text)] for name, text in secs.items() if name not in META]
        # Allowed values answer the most common question, so they come first.
        body.sort(key=lambda s: s[0] not in ("Allowed Values", "Recommended Values"))
        columns.append({
            "id": secs["Column ID"], "name": secs["Display Name"], "ds": ds["id"],
            "desc": md.inline(" ".join(secs["Description"].split())),
            **introduced(path, secs["Version Introduced"]),
            **constraints(path, secs["Content Constraints"], md),
            "url": f"{SITE}/v{version}/columns/{ds['id']}/{slug(secs['Display Name'])}/",
            "body": body,
        })
    columns.sort(key=lambda c: (c["name"].lower(), c["ds"]))
    return {
        "version": tag.removeprefix("v"),
        "source": f"https://github.com/{REPO}/tree/{tag}/specification/datasets",
        "license": "CC BY 4.0, https://creativecommons.org/licenses/by/4.0/",
        "attribution": "Joint Development Foundation Projects, LLC, FinOps Open Cost and Usage "
                       "Specification (FOCUS) Series and its contributors. Reformatted from Markdown.",
        "datasets": sorted(datasets.values(), key=lambda d: d["name"]),
        "columns": columns,
    }


def check_synonyms(columns: list[dict]) -> None:
    bodies: dict[str, str] = {}
    for c in columns:
        bodies[c["id"]] = bodies.get(c["id"], "") + "".join(b for name, b in c["body"] if name == "Allowed Values")
    problems = []
    for group in json.loads(SYNONYMS.read_text(encoding="utf-8")):
        for col in group["columns"]:
            if col not in bodies:
                problems.append(f"{group['terms'][0]!r}: there is no column {col}")
            elif "value" in group and f"<td>{html.escape(group['value'])}</td>" not in bodies[col]:
                problems.append(f"{group['terms'][0]!r}: {col} does not allow {group['value']!r}")
    if problems:
        raise SystemExit("error: fix docs/data/column-synonyms.json:\n  " + "\n  ".join(problems))


def main() -> int:
    if len(sys.argv) > 1:
        tag = sys.argv[1]
    else:
        tag = "v" + json.loads(OUT.read_text(encoding="utf-8"))["version"]
    data = build(tag)
    check_synonyms(data["columns"])
    OUT.parent.mkdir(exist_ok=True)
    # One column per line keeps diffs between releases readable.
    head = {k: v for k, v in data.items() if k != "columns"}
    rows = ",\n".join(json.dumps(c, ensure_ascii=False) for c in data["columns"])
    OUT.write_text(json.dumps(head, ensure_ascii=False, indent=1)[:-2] + ',\n "columns": [\n' + rows + "\n]}\n",
                   encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: FOCUS {data['version']}, {len(data['columns'])} columns, "
          f"{len({c['id'] for c in data['columns']})} unique, {len(data['datasets'])} datasets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

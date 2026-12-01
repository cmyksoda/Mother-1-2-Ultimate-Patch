#!/usr/bin/env python3
"""Lint a MOTHER 2 script (working/m12-strings-english.txt or working-mother/m12-strings-english.txt).

usage: lint-script.py SCRIPT [--against BASELINE] [--tables DIR BASELINE_DIR] [--max-width PX] [--max-lines N] [--quiet]

Checks label bodies for control codes that do not exist or have the wrong length, references to missing labels,
page breaks glued to text, pages with too many lines, lines wider than the text window, continuation lines
without the two-space indent, stray spaces, a print code stuck to a sentence, and non-ASCII characters.
With --against, a finding is only reported when the baseline script's label does not have it, or has a milder
one (fewer lines on a page, a narrower line), so a port is judged by what it adds.
With --tables, every name in DIR's m12-*.json tables must be no wider than the widest name in BASELINE_DIR's table
and the entry counts must match. Exit status is 1 when anything is reported.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CODE_LIST = REPO / "tools" / "ScriptTool" / "m12-codelist.json"
DATA = REPO / "src" / "data"
WIDTHS = DATA / "m2-widths-main.bin"
NAME_TABLES = ("m12-enemynames.json", "m12-itemnames.json", "m12-psinames.json", "m12-psitext.json", "m12-misctext.json",
               "m12-teleport-names.json", "m12-battle-commands.json")
TABLE_FONTS = {"m12-enemynames.json": "m2-widths-battle.bin", "m12-itemnames.json": "m2-widths-main.bin"}  # the fonts names are printed in

LABEL = re.compile(r"\^([A-Za-z][A-Za-z0-9_-]*)\^")
ANY_BRACKET = re.compile(r"\[[^\]]*\]")
REFERENCE = re.compile(r"_([A-Za-z][A-Za-z0-9_-]*)_")
HEX_BYTE = re.compile(r"[0-9A-Fa-f]{2}")
RULES = ("bad-bracket", "bad-length", "missing-label", "glued-page-start", "too-many-lines", "too-wide", "no-indent",
         "trailing-space", "triple-space", "print-after-punctuation", "non-ascii", "text-after-end", "table-too-wide",
         "table-size")


def read_code_lengths():
    text = CODE_LIST.read_text(encoding="utf-8-sig")
    text = re.sub(r"0x([0-9A-Fa-f]+)", lambda m: str(int(m.group(1), 16)), text)
    entries = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    return {e["Identifier"]: None if e.get("IsVariableLength") else e["Length"] for e in entries}


def split_labels(script):
    """Label bodies by name; a label runs to the next one, even in the middle of a line."""
    parts = LABEL.split(script)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


class Lint:
    def __init__(self, max_width, max_lines):
        self.lengths = read_code_lengths()
        self.widths = WIDTHS.read_bytes()
        self.max_width = max_width
        self.max_lines = max_lines

    def width(self, text, widths=None):
        widths = widths or self.widths
        total = 0
        for char in text:
            index = ord(char) - 32
            total += widths[2 * index] if 0 <= index < len(widths) // 2 else 0
        return total

    def check_codes(self, body, labels, add):
        for ref in set(REFERENCE.findall(body)):
            if ref not in labels:
                add("missing-label", ref)
        for bracket in ANY_BRACKET.findall(body):
            tokens = bracket[1:-1].split(" ")
            references = [t for t in tokens if t.startswith("_") and t.endswith("_") and len(t) > 2]
            if not all(HEX_BYTE.fullmatch(t) for t in tokens if t not in references):
                add("bad-bracket", bracket)
                continue
            known = len(tokens) > 1 and tokens[1].upper() == "FF" and int(tokens[0], 16) in self.lengths
            expected = self.lengths[int(tokens[0], 16)] if known else None
            size = len(tokens) - len(references) + 4 * len(references)
            if expected is not None and size != expected:
                add("bad-length", "%s is %d bytes, not %d" % (bracket, size, expected))

    def check_text(self, body, add):
        # Pages end at [02 FF], [1D FF] or [22 FF] and lines at [01 FF]; a line starts with "@" or two spaces.
        for page in re.split(r"\[(?:02|1D|22) FF\]", body):
            lines = re.split(r"\[01 FF\]", page)
            visible = [ANY_BRACKET.sub("", line) for line in lines]
            shown = list(visible)
            while shown and not shown[0].strip():
                shown.pop(0)  # a blank first line scrolls away
            if len(shown) > self.max_lines:
                add("too-many-lines", "%d lines: %s" % (len(shown), shown[0].strip()[:40]), len(shown))
            for index, line in enumerate(visible):
                excerpt = line.strip()[:50]
                if re.search(r"[^\s@\]]@", lines[index]):
                    add("glued-page-start", excerpt)
                width = self.width(line.replace("@", ""))
                if width > self.max_width:
                    add("too-wide", "%d px: %s" % (width, excerpt), width)
                if index > 0 and line.strip() and not line.startswith(("  ", "@")):
                    add("no-indent", excerpt)
                if re.search(r"[^\]] $", lines[index]) and index < len(lines) - 1:
                    add("trailing-space", excerpt)
                if re.search(r"\S   +\S", line.replace("@", " ")):
                    add("triple-space", excerpt)

    def check(self, name, body, labels):
        found = []

        def add(rule, detail="", size=0):
            found.append((name, rule, detail, size))

        self.check_codes(body, labels, add)
        self.check_text(body, add)
        text_only = ANY_BRACKET.sub("", body)
        if any(ord(char) > 126 for char in text_only):
            add("non-ascii", "".join(sorted({c for c in text_only if ord(c) > 126})))
        if re.search(r"[!.?]\[1A FF", body):
            add("print-after-punctuation")
        if re.search(r"\[00 FF\][^\[]*[A-Za-z]{3}", body):
            add("text-after-end")
        return found


def read_names(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data["StringRefs"] if isinstance(data, dict) else data


def lint_tables(alt_dir, base_dir, linter):
    findings = []
    for table in NAME_TABLES:
        path, base_path = Path(alt_dir) / table, Path(base_dir) / table
        new, old = (read_names(p) for p in (path, base_path))
        if len(new) != len(old):
            findings.append((table, "table-size", "%d entries, not %d" % (len(new), len(old)), len(new)))
        if table not in TABLE_FONTS:
            continue
        widths = (DATA / TABLE_FONTS[table]).read_bytes()
        widest = max(linter.width(ref["New"].replace("[00 FF]", ""), widths) for ref in old)
        for ref in new:
            name = ref["New"].replace("[00 FF]", "")
            if linter.width(name, widths) > widest:
                findings.append((table, "table-too-wide", "#%d %s: %d px, widest before %d" % (
                    ref.get("Index", -1), name, linter.width(name, widths), widest), linter.width(name, widths)))
    return findings


def lint_script(path, args):
    script = Path(path).read_text(encoding="utf-8")
    labels = split_labels(script)
    linter = Lint(args.max_width, args.max_lines)
    findings = []
    for name, body in labels.items():
        findings.extend(linter.check(name, body, labels))
    return findings, labels


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("script")
    parser.add_argument("--against", help="baseline script; only findings it does not have are reported")
    parser.add_argument("--tables", nargs=2, metavar=("DIR", "BASELINE_DIR"), help="also check the names in the JSON tables")
    parser.add_argument("--max-width", type=int, default=144, help="inner width of the dialogue window, in pixels")
    parser.add_argument("--max-lines", type=int, default=3, help="lines the text window shows per page")
    parser.add_argument("--quiet", action="store_true", help="print only the counts")
    args = parser.parse_args()

    findings, _ = lint_script(args.script, args)
    if args.against:
        known = {}
        for name, rule, _, size in lint_script(args.against, args)[0]:
            known[name, rule] = max(size, known.get((name, rule), 0))
        findings = [f for f in findings if (f[0], f[1]) not in known or f[3] > known[f[0], f[1]]]

    if args.tables:
        findings.extend(lint_tables(*args.tables, Lint(args.max_width, args.max_lines)))

    counts = Counter(rule for _, rule, _, _ in findings)
    by_rule = defaultdict(list)
    for name, rule, detail, _ in findings:
        by_rule[rule].append((name, detail))
    for rule in RULES:
        if rule in by_rule and not args.quiet:
            print("== %s (%d)" % (rule, counts[rule]))
            for name, detail in by_rule[rule]:
                print("  %s %s" % (name, detail))
    print("%d finding(s): %s" % (len(findings), ", ".join("%s %d" % (r, counts[r]) for r in RULES if counts[r]) or "none"))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

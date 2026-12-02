#!/usr/bin/env python3
"""Bring the MOTHER edition's script (working-mother/m12-strings-english.txt) up to the wording of MaternalBound Redux.

usage: redux-sync.py [--redux DIR] [--script FILE] [--base FILE] [--alignment JSON] [--apply] [--report FILE]
                     [--confidence LIST] [--min-score N] [--accept LABEL ...] [--only LABEL ...] [--skip LABEL ...]
                     [--fixes FILE]

Takes the block-to-label alignment (tools/redux-align.py; recomputed unless --alignment is given) and, for every pair of
Redux pages and our pages whose text differs, builds our page again from Redux's text: Redux's words and pauses, our
codes (names, items, window and flag codes stay where our label has them), our line breaks (words are wrapped to the
144 px window with the real font widths, a forced break in Redux stays one) and at most three lines per page.
Redux pages that none of our pages stands for are added after the page before them.
A pair is left alone, and listed in the report, when
  - two Redux blocks that match the same label disagree about it (several labels have the same text),
  - the pairs' dynamic codes (names, items, numbers) differ in number or kind,
  - our page holds codes in the middle of its text that this tool does not carry over,
  - the new text has other numbers, raw bytes, a stray space before punctuation, an EarthBound name our edition
    replaced, or would not fit in three lines,
  - a Redux page that is not part of the pair is closer to our page than this one.
--accept names labels that were checked by hand: their pairs are acted on whatever the block's confidence and the
pages' similarity. --fixes names a JSON list of {label, find, replace, why}: hand edits (Redux's typos, wording that is
wrong on the GBA) applied to the new text, each find has to occur exactly once in its label or the run stops.
Without --apply nothing is written; the report lists what would change.
The MOTHER edition's script is the pre-sync script (main at 1b279ff) run through
  redux-sync.py --apply --fixes tools/redux-fixes.json
                --accept L2587 L2588 L2702 L2711 L3430 L3432 L3562 L4051 L5704 L2498 L749 L2101
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
import redux_match as rm  # noqa: E402
import redux_text as rt  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
MAX_LINES = 3
RIVAL_MARGIN = 0.03  # how much closer another Redux page may be before the pair is doubted
MEDIUM_SCORE = 0.75  # smallest page similarity to act on in a block that matched only moderately
TYPO = re.compile(r"\S\s+[,.!?;:>)](?!\.)")  # a space before punctuation, as in "$12 ," or "stopped. >"
SENTENCE_END = re.compile(r"[.!?)>\"]\s*$")
NAMES = set(rt.GBA_NAMES.values())
GENERIC = set(rt.GBA_DYNAMIC) - set(rt.GBA_NAMES) - {"9F", "AD"}
PAGE_BREAK = "[02 FF]"
# EarthBound's names for things the MOTHER edition calls by their MOTHER 2 names; Redux still has a few.
EARTHBOUND_NAMES = ("Brick Road", "Runaway Five", "Threed", "Monotoli", "Scaraba", "Pokey", "Topolla", "EarthBound",
                    "Happy-Happy", "Peaceful Rest", "Sky Runner", "Maxwell", "Yogurt", "Jackie's Cafe")


class Skip(Exception):
    """This pair cannot be rewritten safely; the message says why."""


def compatible(redux_kind, our_kind):
    if redux_kind in NAMES:
        return our_kind == redux_kind
    if redux_kind == "user":
        return our_kind == "9F"
    if redux_kind == "target":
        return our_kind == "AD"
    if redux_kind == "delta":
        return our_kind in ("AC", "66")
    return our_kind in GENERIC


class Claim:
    """One Redux block's opinion about a group of our pages: they should read like these Redux pages."""

    def __init__(self, block, first, count, label, ours_first, ours_count, score, confidence, new, old):
        self.block, self.first, self.count = block, first, count
        self.label, self.ours_first, self.ours_count = label, ours_first, ours_count
        self.score, self.confidence, self.new, self.old = score, confidence, new, old

    @property
    def span(self):
        return range(self.ours_first, self.ours_first + self.ours_count)


class Insertion:
    """A Redux page our script has no page for: it goes in after one of our pages."""

    def __init__(self, block, first, label, after, score, confidence, text):
        self.block, self.first, self.label, self.after = block, first, label, after
        self.score, self.confidence, self.text = score, confidence, text


def collect_claims(blocks, labels, alignment, confidences):
    claims = collections.defaultdict(list)
    for name, entry in alignment.items():
        if entry["confidence"] not in confidences:
            continue
        pages = blocks[name].pages
        for label in entry["labels"]:
            for i, a, j, b, score in entry["pairs"][label]:
                new = " ".join(rt.page_text(page) for page in pages[i:i + a])
                old = " ".join(rt.page_text(page) for page in labels[label].pages[j:j + b])
                if any(rt.page_text(page) == old for page in pages):
                    new = old  # another page of the block already reads exactly like ours
                claims[label].append(Claim(name, i, a, label, j, b, score, entry["confidence"], new, old))
    return claims


def support(claim, blocks, labels):
    """How many of the claiming block's other pages read exactly like one of our label's other pages."""
    ours = {rt.page_text(page) for k, page in enumerate(labels[claim.label].pages) if k not in claim.span}
    return sum(1 for k, page in enumerate(blocks[claim.block].pages)
               if not claim.first <= k < claim.first + claim.count and rt.page_text(page) in ours)


def resolve_claims(claims, blocks, labels):
    """Split into changes (one opinion, or all agree, or one block has the most pages in common with the label)
    and conflicts (blocks that disagree over overlapping pages)."""
    changes, conflicts = [], []
    for group in claims.values():
        for claim in group:
            rivals = [other for other in group if other is not claim and set(other.span) & set(claim.span)]
            shape = (claim.ours_first, claim.ours_count)
            agreeing = all(other.new == claim.new and (other.ours_first, other.ours_count) == shape for other in rivals)
            if claim.new == claim.old and not rivals:
                continue
            if agreeing:
                changes.append(claim)
                continue
            scores = sorted((support(c, blocks, labels), id(c)) for c in [claim] + rivals)
            if scores[-1][0] > scores[-2][0] and scores[-1][1] == id(claim):
                changes.append(claim)
            else:
                conflicts.append(claim)
    unique = {}
    for claim in changes:
        if claim.new != claim.old:
            unique.setdefault((claim.label, claim.ours_first, claim.ours_count), claim)
    return list(unique.values()), conflicts


def collect_insertions(blocks, labels, alignment, confidences):
    """Pages of well-matched blocks that none of our pages stands for, unless their words are elsewhere in ours."""
    known = {text for label in labels.values() for text in label.texts}
    found = []
    for name, entry in alignment.items():
        if entry["confidence"] not in confidences or len(entry["labels"]) != 1:
            continue
        label = entry["labels"][0]
        pairs = entry["pairs"][label]
        covered = {k for i, a, _, _, _ in pairs for k in range(i, i + a)}
        for i, text in enumerate(rm.block_texts(blocks[name])):
            before = [j + b - 1 for first, a, j, b, _ in pairs if first + a <= i]
            if i in covered or not text or text in known or not before or max(before) >= len(labels[label].pages):
                continue
            page_text = rt.page_text(blocks[name].pages[i])
            found.append(Insertion(name, i, label, max(before), entry["score"], entry["confidence"], page_text))
    return found


# --- rebuilding a page --------------------------------------------------------------------------------------------

def split_page(page):
    """(lead items, body items, trail items) of one of our pages; the body runs from "@" to the last printed item."""
    items = page["items"]
    start = next((k for k, it in enumerate(items) if it[0] == "t" and "@" in it[1]), None)
    if start is None:
        raise Skip("no page marker")
    if items[start][1].split("@", 1)[0].strip():
        raise Skip("text before the page marker")
    end = [k for k, it in enumerate(items) if k >= start and (it[0] in "ds" or (it[0] == "t" and it[1].strip()))][-1]
    trail = items[end + 1:]
    while trail and trail[0][0] in "pn":
        del trail[0]  # Redux's page has its own closing pause and line break
    return items[:start], items[start:end + 1], trail


def codes_of(body):
    """Our body's dynamic codes, each with the setup codes right before it: [(kind, raw codes)], and its fixed items."""
    groups, fixed, setup = [], [], []
    for item in body:
        if item[0] == "s":
            fixed.append((item[1], item[2]))
        elif item[0] == "o":
            setup.append(item[2])
        elif item[0] == "d":
            groups.append((item[1], "".join(setup) + item[2]))
            setup = []
        elif item[0] == "t" and "@" in item[1][1:]:
            raise Skip("two page markers")
        elif item[0] == "t" and item[1].strip() and setup:
            raise Skip("code inside the text: " + "".join(setup))
    if setup:
        raise Skip("code inside the text: " + "".join(setup))
    return groups, fixed


def put_fixed_items(parts, fixed, widths):
    """Turn the item names our label prints with a fixed code back into that code, in order of appearance."""
    for name, raw in fixed:
        for k, part in enumerate(parts):
            if part[0] == "t" and name in part[1]:
                before, after = part[1].split(name, 1)
                parts[k:k + 1] = [("t", before), ("d", raw, rt.text_width(name, widths)), ("t", after)]
                break
        else:
            raise Skip("item name %s is not in the new text" % name)
    return parts


def mark_page_start(parts, drop_leading_pauses):
    """Make the page open with "@"; a pause that Redux puts in front of the text goes after it (or is dropped when
    our label already pauses before the "@")."""
    first = next((k for k, part in enumerate(parts) if part[0] == "t"), None)
    if drop_leading_pauses and first:
        del parts[:first]
        first = 0
    if first is not None and parts[first][1].startswith("@"):
        parts[first] = ("t", parts[first][1][1:])
    elif first is not None:
        parts[first] = ("t", parts[first][1].lstrip())
    parts.insert(0, ("t", "@"))


def redux_parts(page, codes):
    """A Redux page as layout parts, taking our dynamic codes from the iterator codes."""
    parts = []
    for kind, value, _ in page["items"]:
        if kind == "t":
            parts.append(("t", value))
        elif kind == "p":
            parts.append(("z", rt.pause_code(value)))
        elif kind == "n":
            parts.append(("n",))
        elif kind == "d":
            our_kind, raw = next(codes)
            parts.append(("d", raw, rt.DYNAMIC_WIDTH.get(our_kind, rt.DEFAULT_DYNAMIC_WIDTH)))
        elif value.startswith("["):
            raise Skip("raw bytes in the Redux text: " + value)
    while parts and parts[0][0] == "n":
        del parts[0]
    while parts and parts[-1][0] == "n":
        del parts[-1]
    return parts


def lay_out_pages(redux_pages, codes, fixed, widths, lead_pauses):
    """The group's new body: the Redux pages laid out, joined by page breaks.

    codes: our dynamic codes in order; fixed: our fixed item codes, as (name, raw)."""
    codes = iter(codes)
    bodies = []
    for number, page in enumerate(redux_pages):
        parts = redux_parts(page, codes)
        mark_page_start(parts, lead_pauses and number == 0)
        bodies.extend(split_long(put_fixed_items(parts, fixed, widths), widths))
    return PAGE_BREAK.join(bodies)


def split_long(parts, widths):
    """The page's layout, or two or three pages when it has more lines than the window shows."""
    text = rt.lay_out(parts, widths)
    if text.count(rt.NEWLINE) < MAX_LINES:
        return [text]
    ends = [k for k, part in enumerate(parts) if part[0] == "t" and SENTENCE_END.search(part[1]) and k < len(parts) - 1]
    for k in ends:
        head, tail = parts[:k + 1], parts[k + 1:]
        while tail and tail[0][0] == "z":
            head.append(tail.pop(0))  # a pause after the sentence belongs to the page the sentence ends
        if not any(p[0] == "t" and p[1].strip() for p in tail):
            continue
        tail = [("t", "@" + tail[0][1].lstrip())] + tail[1:] if tail[0][0] == "t" else [("t", "@")] + tail
        pieces = [rt.lay_out(head, widths)] + split_long(tail, widths)
        if all(piece.count(rt.NEWLINE) < MAX_LINES for piece in pieces):
            return pieces
    raise Skip("%d lines" % (text.count(rt.NEWLINE) + 1))


def call_spacing(pages):
    """For each call code in the pages: whether the text right before and after it is a space (None: no text there)."""
    marks = []
    for page in pages:
        items = page["items"]
        for k, (kind, value, _) in enumerate(items):
            if kind == "d" and value in ("call", "86"):
                before = items[k - 1][1] if k and items[k - 1][0] == "t" else ""
                after = items[k + 1][1] if k + 1 < len(items) and items[k + 1][0] == "t" else ""
                marks.append((before[-1:].isspace() if before else None, after[:1].isspace() if after else None))
    return marks


class RivalIndex:
    """Every Redux page text, to check that no other Redux page is a better partner for one of our pages."""

    def __init__(self, blocks):
        self.by_word = collections.defaultdict(set)
        for block in blocks.values():
            for text in rm.block_texts(block):
                for word in set(text.split()):
                    self.by_word[word].add(text)

    def best(self, ours, skip):
        """Highest similarity of our page text to a Redux page text other than skip."""
        votes = collections.Counter(text for word in set(ours.split()) if len(self.by_word[word]) < 400
                                    for text in self.by_word[word])
        return max((rm.ratio(ours, text) for text, _ in votes.most_common(12) if text != skip), default=0.0)


def check_claim(claim, group, redux_pages, ours, rivals):
    """Raise Skip when the new text should not replace ours."""
    wanted = [item[1] for page in redux_pages for item in page["items"] if item[0] == "d"]
    if len(wanted) != len(ours):
        raise Skip("%d dynamic codes in Redux, %d in ours" % (len(wanted), len(ours)))
    for redux_kind, (our_kind, _) in zip(wanted, ours):
        if not compatible(redux_kind, our_kind):
            raise Skip("dynamic code %s against %s" % (redux_kind, our_kind))
    if re.findall(r"\d+", claim.old) != re.findall(r"\d+", claim.new):
        raise Skip("the numbers differ")
    if len(redux_pages) > 1 and any(not re.search(r"[A-Za-z0-9§]", rt.page_text(page)) for page in redux_pages):
        raise Skip("a page with no words")
    if "|" in claim.old:
        raise Skip("note glyph in our text")
    if TYPO.search(claim.new) and not TYPO.search(claim.old):
        raise Skip("space before punctuation in the Redux text")
    if call_spacing(redux_pages) != call_spacing(group):
        raise Skip("spacing around a call code")
    ours_text, redux_text = rt.loose(claim.old), rt.loose(claim.new)
    closer, own = rivals.best(ours_text, redux_text), rm.ratio(ours_text, redux_text)
    if closer > own + RIVAL_MARGIN:
        raise Skip("another Redux page is closer (%.2f against %.2f)" % (closer, own))
    for name in EARTHBOUND_NAMES:
        if re.search(name, claim.new) and not re.search(name, claim.old):
            raise Skip("EarthBound name " + name)


def rewrite_group(pages, claim, redux_pages, widths, rivals):
    """The span and new items for our pages ours_first..+ours_count of a label (pages: the label's pages)."""
    group = pages[claim.ours_first:claim.ours_first + claim.ours_count]
    first, last = group[0], group[-1]
    lead, _, _ = split_page(first)
    _, _, trail = split_page(last)
    ours, fixed = [], []
    for page in group:
        page_lead, page_body, page_trail = split_page(page)
        if page is not first and page_lead or page is not last and page_trail:
            raise Skip("codes between the pages")
        if page is not last and page["end"] != "02":
            raise Skip("pages end with %s" % page["end"])
        groups, items = codes_of(page_body)
        ours.extend(groups)
        fixed.extend(items)
    check_claim(claim, group, redux_pages, ours, rivals)
    text = lay_out_pages(redux_pages, ours, fixed, widths, any(item[0] == "p" for item in lead))
    return first["span"][0], last["span"][1], list(lead) + [("t", text, "")] + list(trail)


def join_items(items):
    return "".join(item[1] if item[0] == "t" else item[2] for item in items)


def insertion_items(items, pages, group, blocks, widths):
    """Replace the terminator of the page before with a page break, the new pages, and the terminator.

    group: insertions that follow the same page of ours, in Redux's order."""
    after = pages[group[0].after]
    terminator = items[after["span"][1]]
    if terminator[0] != "e":
        raise Skip("the page before does not end")
    texts = []
    for insertion in group:
        redux_page = blocks[insertion.block].pages[insertion.first]
        if any(item[0] == "d" for item in redux_page["items"]):
            raise Skip("dynamic codes in a new page")
        parts = redux_parts(redux_page, iter(()))
        mark_page_start(parts, False)
        texts.extend(split_long(parts, widths))
    text = ("t", PAGE_BREAK.join(texts), "")
    page_break = ("e", "02", PAGE_BREAK)
    replacement = [page_break, text, terminator] if terminator[1] != "02" else [terminator, text, page_break]
    return after["span"][1], after["span"][1] + 1, replacement


def apply_to_label(body, label_claims, label_insertions, blocks, widths, report, rivals):
    """The label's new body; changes and skips are added to report."""
    items = rt.gba_items(body)
    pages = rt.gba_pages(body, items)
    operations = []
    for claim in label_claims:
        redux_pages = blocks[claim.block].pages[claim.first:claim.first + claim.count]
        try:
            start, end, new_items = rewrite_group(pages, claim, redux_pages, widths, rivals)
        except Skip as why:
            report["skipped"].append((claim, str(why)))
            continue
        operations.append((start, end, new_items, claim))
    groups = collections.defaultdict(list)
    for insertion in sorted(label_insertions, key=lambda i: i.first):
        groups[insertion.after].append(insertion)
    for group in groups.values():
        try:
            start, end, new_items = insertion_items(items, pages, group, blocks, widths)
        except Skip as why:
            report["skipped"].extend((insertion, str(why)) for insertion in group)
            continue
        operations.extend([(start, end, new_items, group[0])] + [(start, start, [], other) for other in group[1:]])
    for start, end, new_items, source in sorted(operations, key=lambda op: -op[0]):
        old_text = join_items(items[start:end])
        items[start:end] = new_items
        report["changed" if isinstance(source, Claim) else "inserted"].append((source, old_text, join_items(new_items)))
    return join_items(items)


# --- the report and the command line ------------------------------------------------------------------------------

def write_report(path, report, conflicts, args):
    lines = ["# redux-sync report", "", "script %s, confidences %s, min score %.2f" % (
        args.script, args.confidence, args.min_score)]
    lines += ["", "## rewritten (%d)" % len(report["changed"])]
    for claim, old, new in sorted(report["changed"], key=lambda row: row[0].label):
        lines += ["", "%s p%d-%d  %s %.2f (Redux %s page %d)" % (
            claim.label, claim.ours_first, claim.ours_first + claim.ours_count - 1, claim.confidence, claim.score,
            claim.block, claim.first), "  old: " + old, "  new: " + new]
    lines += ["", "## pages added (%d)" % len(report["inserted"])]
    for insertion, _, new in sorted(report["inserted"], key=lambda row: row[0].label):
        lines += ["", "%s after p%d  %s %.2f (Redux %s page %d)" % (
            insertion.label, insertion.after, insertion.confidence, insertion.score, insertion.block, insertion.first),
            "  new: " + new]
    lines += ["", "## skipped (%d)" % len(report["skipped"])]
    for claim, why in sorted(report["skipped"], key=lambda row: row[0].label):
        if isinstance(claim, Insertion):
            lines += ["", "%s after p%d  %s: %s (Redux %s page %d)" % (
                claim.label, claim.after, claim.confidence, why, claim.block, claim.first), "  Redux: " + claim.text]
        else:
            lines += ["", "%s p%d  %s %.2f: %s (Redux %s page %d)" % (
                claim.label, claim.ours_first, claim.confidence, claim.score, why, claim.block, claim.first),
                "  ours:  " + claim.old, "  Redux: " + claim.new]
    lines += ["", "## conflicts (%d)" % len(conflicts)]
    for claim in sorted(conflicts, key=lambda c: c.label):
        lines += ["", "%s p%d  Redux %s: %s" % (claim.label, claim.ours_first, claim.block, claim.new),
                  "  ours:  " + claim.old]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_fixes(bodies, fixes):
    for fix in fixes:
        label = fix["label"]
        copies = bodies.get(label, "").count(fix["find"])
        if copies != 1:
            sys.exit("fixes: %s has %d copies of %r, expected one" % (label, copies, fix["find"]))
        bodies[label] = bodies[label].replace(fix["find"], fix["replace"])


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--redux", default=str(rt.find_redux_dir()))
    parser.add_argument("--script", default=str(REPO / "working-mother" / "m12-strings-english.txt"))
    parser.add_argument("--base", default=str(REPO / "working" / "m12-strings-english.txt"))
    parser.add_argument("--alignment", help="JSON from redux-align.py --json; computed when missing")
    parser.add_argument("--apply", action="store_true", help="write the script (otherwise only report)")
    parser.add_argument("--report", help="write the list of changes and skipped pairs here")
    parser.add_argument("--confidence", default="high,medium", help="block confidences to act on")
    parser.add_argument("--min-score", type=float, default=0.6, help="smallest page similarity to act on")
    parser.add_argument("--accept", nargs="*", default=[], help="labels whose pairs were checked by hand")
    parser.add_argument("--only", nargs="*", default=[], help="act on these labels only")
    parser.add_argument("--skip", nargs="*", default=[], help="never touch these labels")
    parser.add_argument("--fixes", help="JSON list of {label, find, replace} edits applied after the rewrite")
    return parser.parse_args()


def load_blocks(redux, script_dir):
    item_names = rt.read_item_names(redux / "Project_ccscript_definitions_items.ccs",
                                    REPO / "tools" / "ScriptTool" / "item-map.json", script_dir / "m12-itemnames.json")
    files = sorted(str(path) for pattern in ("data_data_*", "shops_*", "dialogue_*")
                   for path in redux.glob("Project_ccscript_%s.ccs" % pattern))
    return rt.parse_ccscript(files, item_names)


def wanted_changes(changes, args):
    """The claims to act on: the page is similar enough (or checked by hand) and the label is not excluded."""
    def floor(claim):
        return args.min_score if claim.confidence == "high" else MEDIUM_SCORE

    return [c for c in changes if (c.label in args.accept or c.score >= floor(c))
            and (not args.only or c.label in args.only) and c.label not in args.skip]


def main():
    args = parse_arguments()
    script_dir = Path(args.script).parent
    blocks = load_blocks(Path(args.redux), script_dir)
    rt.use_item_table(rt.read_table(script_dir / "m12-itemnames.json"))
    labels = rm.load_labels(args.script, args.base)
    if args.alignment:
        alignment = json.loads(Path(args.alignment).read_text(encoding="utf-8"))["blocks"]
    else:
        alignment = rm.align_blocks(blocks, labels, rm.read_anchors(REPO / "working"))

    confidences = set(args.confidence.split(","))
    claims = collect_claims(blocks, labels, alignment, confidences | {"low"})
    for label in claims:
        claims[label] = [c for c in claims[label] if c.confidence != "low" or label in args.accept]
    changes, conflicts = resolve_claims(claims, blocks, labels)
    by_label = collections.defaultdict(list)
    for claim in wanted_changes(changes, args):
        by_label[claim.label].append(claim)
    inserted = collections.defaultdict(list)
    for insertion in collect_insertions(blocks, labels, alignment, confidences):
        if (not args.only or insertion.label in args.only) and insertion.label not in args.skip:
            inserted[insertion.label].append(insertion)

    script = Path(args.script).read_text(encoding="utf-8")
    bodies = rt.split_labels(script)
    report = {"changed": [], "skipped": [], "inserted": []}
    widths, rivals = rt.read_widths(), RivalIndex(blocks)
    for label in sorted(set(by_label) | set(inserted)):
        bodies[label] = apply_to_label(bodies[label], by_label.get(label, []), inserted.get(label, []),
                                       blocks, widths, report, rivals)
    print("rewritten %d pages, added %d, skipped %d; conflicts between Redux blocks %d" % (
        len(report["changed"]), len(report["inserted"]), len(report["skipped"]), len(conflicts)))
    if args.fixes:
        fixes = json.loads(Path(args.fixes).read_text(encoding="utf-8"))
        apply_fixes(bodies, fixes)
        print("applied %d fixes" % len(fixes))
    if args.report:
        write_report(Path(args.report), report, conflicts, args)
    if args.apply:
        parts = rt.LABEL.split(script)
        Path(args.script).write_text(parts[0] + "".join("^%s^%s" % (parts[k], bodies[parts[k]])
                                                         for k in range(1, len(parts), 2)), encoding="utf-8")
        print("wrote", args.script)
    return 0


if __name__ == "__main__":
    sys.exit(main())

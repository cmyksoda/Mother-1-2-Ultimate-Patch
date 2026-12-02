#!/usr/bin/env python3
"""Map the text blocks of MaternalBound Redux (CCScript) to the L#### labels of our script and report how it went.

usage: redux-align.py [--redux DIR] [--script FILE] [--base FILE] [--json OUT] [--list KIND] [--commit SHA]

Redux blocks are named after EarthBound ROM addresses (l_0xc74c07); our labels come from the Japanese game's order, so
the two are matched by their English text. working/m12-strings-english.txt (--base, the EarthBound script) is the
bridge: a Redux page may match a label's page in either --script (the MOTHER edition's script) or the base.
Each block gets the label or labels that explain its pages best, with a confidence:
  high    90% or more of the block's text found, and one label (or labels with identical text)
  medium  75% or more        low  55% or more        none  anything less
--list prints the blocks of one kind: weak (low or none), reworded (pages that differ), new (pages with no partner).
Exit status is always 0; the alignment is data for tools/redux-sync.py.
"""
import argparse
import collections
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
import redux_match as rm  # noqa: E402
import redux_text as rt  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SOURCES = ("Project_ccscript_data_data_*.ccs", "Project_ccscript_shops_*.ccs", "Project_ccscript_dialogue_*.ccs")
CONFIDENCES = ("high", "medium", "low", "none")


def read_redux(directory, item_names=None):
    files = sorted(path for pattern in SOURCES for path in glob.glob(str(Path(directory) / pattern)))
    return rt.parse_ccscript(files, item_names)


def classify_pages(block, labels, alignment):
    """Groups of the block's pages: (first page, pages, kind, our label, our first page, our pages).

    kind is "same", "style" (case or punctuation only), "reworded", or "new" for pages with no partner."""
    name = alignment["labels"][0] if alignment["labels"] else None
    covered, rows = set(), []
    for i, a, j, b, score in alignment["pairs"].get(name, []):
        theirs = " ".join(rt.page_text(page) for page in block.pages[i:i + a])
        ours = " ".join(rt.page_text(page) for page in labels[name].pages[j:j + b])
        kind = "same" if theirs == ours else "style" if score >= 0.999 else "reworded"
        rows.append((i, a, kind, name, j, b))
        covered.update(range(i, i + a))
    texts = rm.block_texts(block)
    rows.extend((i, 1, "new", None, 0, 0) for i in range(len(texts)) if texts[i] and i not in covered)
    return sorted(rows)


def summarize(blocks, labels, alignment):
    print("Redux blocks with text: %d of %d read; our labels: %d (%d with text pages)" % (
        len(alignment), len(blocks), len(labels), sum(1 for label in labels.values() if label.pages)))
    by_confidence = collections.Counter(entry["confidence"] for entry in alignment.values())
    print("alignment: " + ", ".join("%s %d" % (c, by_confidence[c]) for c in CONFIDENCES))
    pages = collections.Counter()
    matched_labels = set()
    for name, entry in alignment.items():
        if entry["confidence"] in ("high", "medium"):
            matched_labels.update(entry["labels"])
            for first, count, kind, *_ in classify_pages(blocks[name], labels, entry):
                pages[(entry["confidence"], kind)] += count
    for confidence in ("high", "medium"):
        print("pages in %s blocks: " % confidence + ", ".join(
            "%s %d" % (kind, pages[(confidence, kind)]) for kind in ("same", "style", "reworded", "new")))
    with_text = [name for name, label in labels.items() if label.pages]
    print("our labels with text matched by a high or medium block: %d of %d" % (
        sum(1 for name in with_text if name in matched_labels), len(with_text)))


def list_blocks(kind, blocks, labels, alignment):
    for name, entry in sorted(alignment.items()):
        block = blocks[name]
        rows = classify_pages(block, labels, entry)
        wanted = (kind == "weak" and entry["confidence"] in ("low", "none")) or \
                 (kind != "weak" and any(row[2] == kind for row in rows))
        if wanted:
            texts = " / ".join(rm.block_texts(block))[:90]
            print("%s %s:%d %s %s %s" % (name, block.source, block.line, entry["confidence"],
                                          ",".join(entry["labels"][:3]), texts))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--redux", default=str(rt.find_redux_dir()), help="folder with the Redux ccscript files")
    parser.add_argument("--script", default=str(REPO / "working-mother" / "m12-strings-english.txt"))
    parser.add_argument("--base", default=str(REPO / "working" / "m12-strings-english.txt"))
    parser.add_argument("--commit", help="Redux commit the folder holds (default: the COMMIT file next to it)")
    parser.add_argument("--json", help="write the alignment here")
    parser.add_argument("--list", choices=("weak", "reworded", "new", "style"))
    args = parser.parse_args()

    item_names = rt.read_item_names(Path(args.redux) / "Project_ccscript_definitions_items.ccs",
                                    REPO / "tools" / "ScriptTool" / "item-map.json",
                                    Path(args.script).parent / "m12-itemnames.json")
    blocks = read_redux(args.redux, item_names)
    rt.use_item_table(rt.read_table(Path(args.script).parent / "m12-itemnames.json"))
    labels = rm.load_labels(args.script, args.base)
    anchors = rm.read_anchors(REPO / "working")
    alignment = rm.align_blocks(blocks, labels, anchors)
    commit = args.commit or rt.redux_commit(args.redux)
    print("Redux commit %s" % (commit or "unknown"))
    summarize(blocks, labels, alignment)
    if args.list:
        list_blocks(args.list, blocks, labels, alignment)
    if args.json:
        document = {"redux_commit": commit, "blocks": alignment}
        Path(args.json).write_text(json.dumps(document, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

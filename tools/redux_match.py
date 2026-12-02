"""Match Redux text blocks to the labels of our script by their English text (tools/redux-align.py, redux-sync.py).

The EarthBound script (working/) is the bridge: a Redux page that equals a base page and a label whose base text was
reworded by the port both point at the same label, so a page matches if it is close to either version.
Pages are paired in order, one to one or in groups (Redux and our script split long text into pages differently).
"""
import collections
import difflib
import json
import math
from functools import lru_cache
from pathlib import Path

import redux_text as rt

MATCH_FLOOR = 0.55   # a page pair counts as the same page above this ratio
CANDIDATES = 10      # labels examined per block
SHORT_TEXT = 60      # texts shorter than this (both together) are compared letter by letter
GROUP_FLOOR = 0.7    # a page pair made of several pages must match at least this well
TIE_MARGIN = 0.03    # labels this close to the best one are kept as a group
GROUPS = ((1, 1), (1, 2), (2, 1), (1, 3), (3, 1), (2, 2))  # (Redux pages, our pages) that may form one pair


@lru_cache(maxsize=None)
def ratio(a, b):
    """Similarity of two loose page texts, 0 to 1: by letters when short, by words otherwise (much faster)."""
    if a == b:
        return 1.0
    if len(a) + len(b) < SHORT_TEXT:
        left, right = a, b
    else:
        left, right = a.split(), b.split()
        shared = len(set(left) & set(right))
        if 2 * shared < MATCH_FLOOR * (len(left) + len(right)):
            return 0.0
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio()


class Label:
    """A script label: its pages in our (mother) script and, where the page count agrees, in the base script."""

    def __init__(self, name, mother_body, base_body):
        self.name = name
        self.pages = rt.gba_pages(mother_body)
        base_pages = rt.gba_pages(base_body) if base_body is not None else []
        self.texts = [rt.loose(rt.page_text(page)) for page in self.pages]
        same_shape = len(base_pages) == len(self.pages)
        self.base_texts = [rt.loose(rt.page_text(page)) for page in base_pages] if same_shape else self.texts

    def similarity(self, text, first, count):
        """How close text is to our pages first..first+count-1 read as one, in our script or in the base."""
        ours = " ".join(self.texts[first:first + count])
        base = " ".join(self.base_texts[first:first + count])
        return max(ratio(text, ours), ratio(text, base))


def load_labels(mother_path, base_path):
    mother = rt.split_labels(Path(mother_path).read_text(encoding="utf-8"))
    base = rt.split_labels(Path(base_path).read_text(encoding="utf-8"))
    return {name: Label(name, body, base.get(name)) for name, body in mother.items()}


def block_texts(block):
    return [rt.loose(rt.page_text(page)) for page in block.pages]


def align_pages(texts, label):
    """Best in-order pairing of a block's pages with a label's. Returns [(i, count, j, count, score)]."""
    rows, cols = len(texts), len(label.texts)
    best = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    choice = [[None] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        for j in range(cols + 1):
            if i and best[i - 1][j] >= best[i][j]:
                best[i][j], choice[i][j] = best[i - 1][j], "skip-redux"
            if j and best[i][j - 1] > best[i][j]:
                best[i][j], choice[i][j] = best[i][j - 1], "skip-ours"
            for a, b in GROUPS:
                if i >= a and j >= b:
                    score = label.similarity(" ".join(texts[i - a:i]), j - b, b)
                    gain = best[i - a][j - b] + (score - MATCH_FLOOR + 0.001) * a
                    if score >= (MATCH_FLOOR if (a, b) == (1, 1) else GROUP_FLOOR) and gain > best[i][j]:
                        best[i][j], choice[i][j] = gain, (a, b, score)
    pairs, i, j = [], rows, cols
    while i > 0 and j > 0:
        move = choice[i][j]
        if move == "skip-redux":
            i -= 1
        elif move == "skip-ours":
            j -= 1
        elif move is None:
            break
        else:
            a, b, score = move
            pairs.append((i - a, a, j - b, b, score))
            i, j = i - a, j - b
    return pairs[::-1]


def score_pair(texts, label):
    """How well a label explains a block: the pairs, the share of the block's pages found, the share of the label's."""
    if not texts or not label.texts:
        return [], 0.0, 0.0
    pairs = align_pages(texts, label)
    recall = sum(score * a for _, a, _, _, score in pairs) / len(texts)
    precision = sum(score * b for _, _, _, b, score in pairs) / len(label.texts)
    return pairs, recall, precision


class Index:
    """Word index over the label pages, for picking the labels worth scoring."""

    def __init__(self, labels):
        self.pages = collections.defaultdict(set)
        self.words = collections.defaultdict(set)
        for label in labels.values():
            for text in set(label.texts) | set(label.base_texts):
                if text:
                    self.pages[text].add(label.name)
                for word in set(text.split()):
                    self.words[word].add(label.name)
        self.pages = {text: sorted(names) for text, names in self.pages.items()}
        self.words = {word: sorted(names) for word, names in self.words.items()}
        self.count = len(labels)

    def candidates(self, texts):
        votes = collections.Counter()
        for text in texts:
            for name in self.pages.get(text, ()):
                votes[name] += 4.0
            words = text.split()
            for word in dict.fromkeys(words):
                holders = self.words.get(word)
                if holders and len(holders) < 300:
                    weight = math.log(self.count / len(holders))
                    for name in holders:
                        votes[name] += weight / (1 + len(words) ** 0.5)
        ranked = sorted(votes.items(), key=lambda vote: (-vote[1], vote[0]))  # equal votes: by label name
        return [name for name, _ in ranked[:CANDIDATES]]


def confidence(score, group, identical):
    if score >= 0.9 and (group == 1 or identical):
        return "high"
    if score >= 0.75:
        return "medium"
    if score >= 0.55:
        return "low"
    return "none"


def entry_for(scored, labels, how="text"):
    """The alignment entry for a block from its scored candidates [(score, label, pairs, recall)], best first."""
    if not scored:
        return {"labels": [], "score": 0.0, "recall": 0.0, "confidence": "none", "how": how, "pairs": {}}
    top = scored[0][0]
    group = [row for row in scored if row[0] >= top - TIE_MARGIN and row[0] >= MATCH_FLOOR]
    identical = len({tuple(labels[row[1]].texts) for row in group}) <= 1
    return {
        "labels": [row[1] for row in group],
        "score": round(top, 3),
        "recall": round(scored[0][3], 3),
        "confidence": confidence(top, len(group), identical),
        "how": how,
        "pairs": {row[1]: [(i, a, j, b, round(s, 3)) for i, a, j, b, s in row[2]] for row in group},
    }


def anchor_candidates(entries, alignment, labels):
    """Blocks the EarthBound text pointer table names for a label, trusted where the table is in step with the text.

    entries: [(block, label)] in table order. The EB table runs a little ahead of ours (one or two entries), so the
    shift is read from entries both sides already agree on and used only where it is the same before and after."""
    position = {block: k for k, (block, _) in enumerate(entries)}
    shift = {}
    for block, entry in alignment.items():
        if entry["confidence"] == "high" and len(entry["labels"]) == 1 and block in position:
            for k, (_, label) in enumerate(entries):
                if label == entry["labels"][0]:
                    shift[k] = position[block] - k
    chosen = {}
    for k, (_, label) in enumerate(entries):
        before = next((shift[m] for m in range(k - 1, max(k - 8, -1), -1) if m in shift), None)
        after = next((shift[m] for m in range(k + 1, min(k + 8, len(entries))) if m in shift), None)
        offset = shift.get(k, before if before == after else None)
        if offset is not None and 0 <= k + offset < len(entries) and label in labels:
            chosen[entries[k + offset][0]] = label
    return chosen


def align_blocks(blocks, labels, anchors=()):
    """{block name: entry} for every block with text pages: labels, score, confidence, how (text or anchor), pairs."""
    index = Index(labels)
    texts_of = {name: block_texts(block) for name, block in blocks.items()}
    result = {}
    for name, texts in texts_of.items():
        if not any(texts):
            continue
        scored = []
        for label_name in index.candidates(texts):
            pairs, recall, precision = score_pair(texts, labels[label_name])
            scored.append((0.7 * recall + 0.3 * precision, label_name, pairs, recall))
        scored.sort(key=lambda row: (-row[0], row[1]))
        result[name] = entry_for(scored, labels)
    for block, label in anchor_candidates(list(anchors), result, labels).items():
        if block not in result or result[block]["confidence"] == "high":
            continue
        pairs, recall, precision = score_pair(texts_of[block], labels[label])
        score = 0.7 * recall + 0.3 * precision
        if recall >= 0.4 and score > result[block]["score"]:
            result[block] = entry_for([(score, label, pairs, recall)], labels, how="anchor")
    return result


def read_anchors(working_dir):
    """[(block, label)] from the EarthBound pointer table, in table order (EB text pointer, our label by index)."""
    entries = json.loads((Path(working_dir) / "eb-tpt-primary.json").read_text(encoding="utf-8"))
    return [("l_0x%x" % (0xC00000 + entry["OldPointer"]), entry["Label"]) for entry in entries]

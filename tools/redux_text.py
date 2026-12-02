"""Shared readers for the Redux/GBA script tools (tools/redux-align.py, tools/redux-sync.py).

Redux side: CCScript blocks (labels such as l_0xc74c07 are EarthBound ROM addresses) cut into pages of text.
GBA side: the ^L####^ label bodies of m12-strings-english.txt, cut into the same kind of pages.
A page is a list of items (kind, value, raw): "t" text, "p" pause in frames, "n" line break, "d" dynamic code that
prints a name or number (value = what it prints), "o" any other code. raw is the code as it is written in our script.
"""
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WIDTHS = REPO / "src" / "data" / "m2-widths-main.bin"
WINDOW_WIDTH = 144


def find_redux_dir():
    """The folder with the Redux ccscript files: project-data/masaru2/redux/ccs, here or in the main repo."""
    for base in (REPO / "project-data", REPO.parent):
        if (base / "masaru2" / "redux" / "ccs").is_dir():
            return base / "masaru2" / "redux" / "ccs"
    return REPO / "project-data" / "masaru2" / "redux" / "ccs"


def redux_commit(directory):
    """The commit named in the COMMIT file next to the Redux folder, if there is one."""
    path = Path(directory).parent / "COMMIT"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""

# --- Redux (CCScript) ---------------------------------------------------------------------------------------------

PAGE_END = {"next": "02", "end": "1D", "wait": "1D", "promptw": "22", "prompt": "22"}
VISIBLE_COMMANDS = {"call", "number", "number_input"}  # print something while a page is shown
SILENT_COMMANDS = {"swap", "get_char_at_pos", "get_action_arg", "diam", "remove_queued_item", "text_pos", "font_normal",
                   "font_saturn", "ctoarg"}
SILENT_CONSTRUCTS = {"swap", "get_action_arg", "wait"}
BLOCK_START = re.compile(r"^([A-Za-z_][\w]*):\s*(?://.*)?$")
NOTE_BYTE = "[AC]"
SHORT_PAUSES = (("//", 10), ("|", 15), ("/", 5))
NAME_CODES = {8: "ness", 30: "paula", 52: "jeff", 74: "poo", 3: "king", 4: "food", 5: "thing"}
NAME_INDEX = {1: "ness", 2: "paula", 3: "jeff", 4: "poo", 7: "king"}


def demote_calls(items):
    """A call before the first or after the last text of a page runs a script; only calls inside the text print."""
    shown = [k for k, it in enumerate(items) if it[0] == "t" and it[1].replace("@", "").strip()]
    if not shown:
        return items
    return [("o", it[2] or it[1], it[2]) if it[0] == "d" and it[1] in ("call", "86") and not shown[0] < k < shown[-1]
            else it for k, it in enumerate(items)]


class Block:
    def __init__(self, name, source, line):
        self.name, self.source, self.line = name, source, line
        self.tokens = []  # ("s", text) | ("c", name, args)
        self.pages = []


def scan_statement(line):
    """Split one source line into string and command tokens; comments are dropped."""
    tokens, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch in " \t":
            i += 1
        elif line.startswith("//", i):
            break
        elif ch == '"':
            j = i + 1
            while j < n and line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            tokens.append(("s", line[i + 1:j]))
            i = j + 1
        elif ch.isalpha() or ch == "_":
            j = i
            while j < n and (line[j].isalnum() or line[j] in "_."):
                j += 1
            name, args = line[i:j], ""
            if j < n and line[j] == "(":
                depth, k, in_string = 0, j, False
                while k < n:
                    if line[k] == '"':
                        in_string = not in_string
                    elif not in_string and line[k] == "(":
                        depth += 1
                    elif not in_string and line[k] == ")":
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                args, j = line[j + 1:k], k + 1
            tokens.append(("c", name.split(".")[-1], args))
            i = j
        else:
            i += 1
    return tokens


def dynamic_kind(text):
    """Name the kind of a {...} construct inside a Redux string."""
    match = re.fullmatch(r"\{(\w+)(?:\((-?\w+)\))?\}", text)
    if not match:
        return "other"
    word, arg = match.groups()
    if word == "stat" and arg and arg.isdigit():
        return NAME_CODES.get(int(arg), "stat")
    if word == "name" and arg and arg.lstrip("-").isdigit():
        return NAME_INDEX.get(int(arg), "name")
    return word


def string_items(text, item_names=None):
    """Redux string -> items. Pause shortcuts and {...} constructs become pause and dynamic items.

    {itemname(SYMBOL)} for a named item is written out as the item's name (item_names: SYMBOL -> name)."""
    items, plain = [], []

    def flush():
        if plain:
            items.append(("t", "".join(plain), ""))
            plain.clear()

    i = 0
    while i < len(text):
        for mark, frames in SHORT_PAUSES:
            if text.startswith(mark, i):
                flush()
                items.append(("p", frames, ""))
                i += len(mark)
                break
        else:
            if text[i] == "{":
                end = text.find("}", i)
                construct = text[i:end + 1]
                named = re.fullmatch(r"\{itemname\(([A-Z_0-9]+)\)\}", construct)
                if named and item_names and named.group(1) in item_names:
                    plain.append(item_names[named.group(1)])
                    i = end + 1
                    continue
                flush()
                pause = re.fullmatch(r"\{pause\((\d+)\)\}", construct)
                kind = dynamic_kind(construct)
                if pause:
                    items.append(("p", int(pause.group(1)), ""))
                elif kind in SILENT_CONSTRUCTS:
                    items.append(("o", construct, ""))
                else:
                    items.append(("d", kind, ""))
                i = end + 1
            elif text.startswith(NOTE_BYTE, i):
                plain.append("|")  # the music note; our font draws it where "|" is
                i += len(NOTE_BYTE)
            elif text[i] == "[":
                end = text.find("]", i)
                flush()
                items.append(("o", text[i:end + 1], ""))
                i = end + 1
            elif text[i] == "\\" and i + 1 < len(text):
                plain.append(text[i + 1])
                i += 2
            else:
                plain.append(text[i])
                i += 1
    flush()
    return items


def build_pages(block, item_names=None):
    """Cut a block's tokens into pages: runs of text ended by next/end/wait/promptw or by any other command."""
    pages, items = [], []

    def close(kind):
        nonlocal items
        if any(it[0] == "t" and it[1].strip() for it in items):
            pages.append({"items": demote_calls(items), "end": kind})
        items = []

    for token in block.tokens:
        if token[0] == "s":
            items.extend(string_items(token[1], item_names))
            continue
        _, name, args = token
        if name in PAGE_END:
            close(name)
        elif name == "pause":
            items.append(("p", int(args) if args.isdigit() else 0, ""))
        elif name == "linebreak":
            items.append(("n", None, ""))
        elif name in VISIBLE_COMMANDS:
            items.append(("d", name, ""))
        elif name in SILENT_COMMANDS:
            items.append(("o", name, ""))
        elif name == "eob":
            close("eob")
        else:
            close("cmd:" + name)
    close("eob")
    block.pages = pages


def parse_ccscript(paths, item_names=None):
    """Read CCScript files into {label: Block}; labels are the l_0x... names."""
    blocks = {}
    for path in paths:
        block, in_file = None, []
        for number, raw in enumerate(Path(path).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            match = BLOCK_START.match(raw)
            if match:
                block = Block(match.group(1), Path(path).name, number)
                blocks[block.name] = block
                in_file.append(block)
                continue
            if block is None or not raw.startswith((" ", "\t")):
                continue
            block.tokens.extend(scan_statement(raw))
        for block in in_file:
            build_pages(block, item_names)
    return blocks


def read_table(path):
    """{index: name} of one of the m12-*names.json tables."""
    refs = json.loads(Path(path).read_text(encoding="utf-8-sig"))["StringRefs"]
    return {ref["Index"]: ref["New"].replace("[00 FF]", "") for ref in refs}


def read_item_names(definitions, item_map, item_names):
    """{SYMBOL: our name for that item}: Redux's item constants -> EarthBound item id -> our table index -> our name."""
    source = Path(definitions).read_text(encoding="utf-8")
    ids = {m.group(1): int(m.group(2)) for m in re.finditer(r"define\s+(\w+)\s*=\s*(\d+)", source)}
    ours = {}
    for entry in json.loads(Path(item_map).read_text(encoding="utf-8-sig")):
        ours.setdefault(entry["First"], entry["Second"])
    names = read_table(item_names)
    return {symbol: names[ours[number]] for symbol, number in ids.items() if number in ours and ours[number] in names}


# --- GBA script ---------------------------------------------------------------------------------------------------

LABEL = re.compile(r"\^([A-Za-z][A-Za-z0-9_-]*)\^")
CODE = re.compile(r"\[([0-9A-Fa-f]{2}) FF((?: [^\]]*)?)\]")
GBA_PAGE_END = {"02", "1D", "22", "00"}
GBA_NAMES = {"0C": "leader", "0D": "ness", "0E": "paula", "0F": "jeff", "10": "poo", "11": "food", "12": "thing",
             "15": "king"}
GBA_DYNAMIC = {"1A", "1E", "1F", "23", "24", "25", "26", "27", "28", "29", "2A", "2B", "2D", "2E", "63", "66", "67",
               "86", "9F", "AC", "AD"} | set(GBA_NAMES)  # codes that print something


# The number in [90 FF xx] -> item name, for items our script names with a fixed code.
ITEM_NAMES_BY_CODE = {}


def use_item_table(names):
    """names: our item table, index -> name; [90 FF xx] names item xx - 1."""
    ITEM_NAMES_BY_CODE.clear()
    ITEM_NAMES_BY_CODE.update({index + 1: name for index, name in names.items() if name.strip()})


def merge_static_items(items):
    """[90 FF xx][1A FF 02 00] with xx not 00 prints one fixed item: ("s", name, both codes)."""
    merged, k = [], 0
    while k < len(items):
        item = items[k]
        match = re.fullmatch(r"\[90 FF ([0-9A-F]{2})\]", item[2]) if item[0] == "o" else None
        following = items[k + 1] if k + 1 < len(items) else None
        if match and following and following[2] == "[1A FF 02 00]" and int(match.group(1), 16) in ITEM_NAMES_BY_CODE:
            merged.append(("s", ITEM_NAMES_BY_CODE[int(match.group(1), 16)], item[2] + following[2]))
            k += 2
        else:
            merged.append(item)
            k += 1
    return merged


def split_labels(script):
    """{label: body}; a label runs to the next one, even in the middle of a line."""
    parts = LABEL.split(script)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def gba_items(body):
    """Label body -> items (see the module docstring); page-end codes are items too, as ("e", id, raw)."""
    items, position = [], 0
    for match in CODE.finditer(body):
        if match.start() > position:
            items.append(("t", body[position:match.start()], ""))
        ident, raw = match.group(1).upper(), match.group(0)
        if ident in GBA_PAGE_END:
            items.append(("e", ident, raw))
        elif ident == "01":
            items.append(("n", None, raw))
        elif ident == "1B":
            items.append(("p", int(match.group(2).split()[0], 16), raw))
        elif ident in GBA_NAMES:
            items.append(("d", GBA_NAMES[ident], raw))
        elif ident in GBA_DYNAMIC:
            items.append(("d", ident, raw))
        else:
            items.append(("o", raw, raw))
        position = match.end()
    if position < len(body):
        items.append(("t", body[position:], ""))
    return merge_static_items(items)


def gba_pages(body, items=None):
    """Pages of a label body: runs of items that hold text, ended by a page-end code (the end code is kept).

    Each page records its span (first and last item index in the body's item list) so a page can be swapped out."""
    items = items if items is not None else gba_items(body)
    pages, first = [], 0

    def add(last, end):
        run = items[first:last]
        if any(it[0] == "t" and it[1].replace("@", "").strip() for it in run):
            pages.append({"items": demote_calls(run), "end": end, "span": (first, last)})

    for index, item in enumerate(items):
        if item[0] == "e":
            add(index, item[1])
            first = index + 1
    add(len(items), None)
    return pages


# --- comparing text -----------------------------------------------------------------------------------------------

def page_text(page):
    """The visible words of a page; dynamic codes become a section sign, runs of them one sign.

    Items before the "@" page marker are setup codes, not text."""
    items = page["items"]
    start = next((k for k, it in enumerate(items) if it[0] == "t" and "@" in it[1]), 0)
    out = []
    for item in items[start:]:
        if item[0] == "t":
            out.append(item[1].replace("@", ""))
        elif item[0] == "s":
            out.append(item[1])
        elif item[0] == "n":
            out.append(" ")
        elif item[0] == "d" and not (out and out[-1] == "\u00a7"):
            out.append("\u00a7")
    return re.sub(r"\s+", " ", "".join(out)).strip()


def loose(text):
    """Lowercase letters and digits, dynamic codes kept, for fuzzy matching; a page without words keeps its marks."""
    text = text.lower().replace("\u2019", "'")
    words = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9'\u00a7 ]+", " ", text)).strip()
    return words or re.sub(r"\s+", "", text)


def read_widths():
    return WIDTHS.read_bytes()


def text_width(text, widths):
    return sum(widths[2 * (ord(c) - 32)] for c in text if 0 <= ord(c) - 32 < len(widths) // 2)


# --- laying text out in the GBA window ----------------------------------------------------------------------------

NEWLINE = "[01 FF]"
INDENT = "  "
# Printed width is not known until the game runs; these are what a name or number can take at most.
DYNAMIC_WIDTH = {"ness": 36, "paula": 36, "jeff": 36, "poo": 36, "king": 36, "leader": 36, "food": 60, "thing": 60,
                 "user": 48, "target": 48, "1A": 60}
DEFAULT_DYNAMIC_WIDTH = 30


def pause_code(frames):
    return "[1B FF %02X %02X]" % (frames & 0xFF, frames >> 8)


def lay_out(parts, widths, limit=WINDOW_WIDTH):
    """Wrap a page body. parts: ("t", text), ("z", code) zero width, ("d", code, width), ("n",) forced break.

    Returns the body as it goes into the script, lines joined with [01 FF] and indented by two spaces."""
    atoms, current, separator, forced = [], [], "", False

    def finish():
        nonlocal current, separator, forced
        if current:
            atoms.append((separator, forced, current))
            current, separator, forced = [], "", False

    for part in parts:
        if part[0] == "t":
            for run in re.findall(r"\s+|\S+", part[1]):
                if run.isspace():
                    finish()
                    separator = run
                else:
                    current.append((run, text_width(run, widths)))
        elif part[0] == "z":
            current.append((part[1], 0))
        elif part[0] == "d":
            current.append((part[1], part[2]))
        elif part[0] == "n":
            finish()
            forced = True
    finish()

    space = text_width(" ", widths)
    lines, line, line_width = [], "", 0
    for separator, forced, pieces in atoms:
        word = "".join(piece for piece, _ in pieces)
        word_width = sum(width for _, width in pieces)
        gap = separator if line.strip("@") else ""
        if not line:
            line, line_width = word, word_width
        elif forced or line_width + len(gap) * space + word_width > limit:
            lines.append(line)
            indent = "" if word.startswith("@") else INDENT  # "@" opens a paragraph; it takes the indent's place
            line, line_width = indent + word, len(indent) * space + word_width
        else:
            line += gap + word
            line_width += len(gap) * space + word_width
    lines.append(line)
    return NEWLINE.join(lines)

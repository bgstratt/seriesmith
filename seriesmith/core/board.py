"""
board.py -- a script as the storyboard sees it (docs/PLAN.md, the storyboard).

    read(text)        -> the script as a list of blocks, each holding its own lines exactly
    text_of(doc)      -> the script again, byte for byte
    outline(doc)      -> acts, beats, the runs of a sequence inside a beat, and their shots

Model-free and stdlib only. A block is one thing the board can see (a beat line, a sequence, a
shot) and the lines that go with it: hand comments, blank lines and anything else the board doesn't
read stay inside a block, so whatever isn't edited comes back as it went in. A draft is an ordinary
script: nothing here needs a shot, a sequence, or for the script to be valid. It's what the
script says that is shown; the build (core/story.py) is still what checks it.

The comments the board reads, none of which the build does:

    // structure: Three-Act     which structure it follows (core/spotting.py reads this too)
    // duration: 22:00          the length it's aiming at; seconds, m:ss or h:mm:ss
    // act: My Own Act          the act of the beat below, when it isn't the structure's own
    // beat: Inciting Incident  a beat (the score reads this too)

An act holds until the next `// act:`, or a beat the structure itself puts in an act.
"""
from __future__ import annotations

import re
import struct
import zlib

from seriesmith.core import spotting as SP
from seriesmith.core.story import META_KEYS

_MARK = re.compile(r"^//\s*(structure|duration|act|beat)\b:?\s*(.*?)\s*$")
_DIALOGUE = re.compile(r"^[A-Z][A-Z0-9_ '\-]*?\s*(?:\([^)]*\))?\s*:\s*.+$")
_FIELD = re.compile(r"^([a-z_]+)\s*:\s*(.*)$")
_AGAIN = re.compile(r"\s*\(again\)\s*$")


def gray_card() -> bytes:
    """The picture a new stand-in holds, so a blocked episode renders as it is: a small flat gray
    PNG, the same bytes every time, which is how a stand-in still holding it is told from one that
    has been given a picture. The hold scales it up."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    width, height, gray = 32, 18, 72
    rows = b"".join(b"\0" + bytes((gray, gray, gray)) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def seconds_of(value: str) -> float | None:
    """`90`, `1:30` or `1:02:30` in seconds; None for anything else, or for nothing above zero."""
    parts = value.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        return None
    total = 0.0
    for part in parts:
        total = total * 60 + float(part)
    return total if total > 0 else None


def _is_comment(line: str) -> bool:
    return line.strip().startswith("//")


def _starts(line: str) -> str | None:
    """The kind of block `line` opens, as core/story.py reads a line; None if it opens none."""
    if _is_comment(line):
        m = _MARK.match(line.strip())
        return m.group(1) if m else None
    bare = line.rstrip()
    if bare.startswith("## "):
        return "shot"
    if bare.startswith("# "):
        return "sequence"
    return None


def _shot_view(lines: list[str]) -> dict:
    """What the board shows of a shot, read from its own lines."""
    view: dict = {"id": "", "who": [], "target": None, "first": None, "continuous": None, "size": None,
                  "seconds": None, "timing": None, "action": "", "lines": 0}
    action: list[str] = []
    seen_header = False
    for raw in lines:
        line = raw.rstrip()
        if not line.strip() or _is_comment(line):
            continue
        if not seen_header:
            if line.startswith("## "):
                bits = line[3:].split()
                view["id"] = bits[0] if bits else ""
                seen_header = True
            continue
        if _DIALOGUE.match(line):
            view["lines"] += 1
            continue
        m = _FIELD.match(line)
        if not (m and m.group(1) in META_KEYS):
            action.append(line.strip())
            continue
        key, value = m.group(1), m.group(2).strip()
        if key in ("who", "cast"):
            view["who"] += [c.strip() for c in value.split(",") if c.strip() and c.strip() not in view["who"]]
        elif key in ("dur", "duration"):
            low = value.lower()
            if low == "auto" or low.split(" ")[0] == "model":
                view["timing"] = low.split(" ")[0]
            else:
                try:
                    view["seconds"] = float(value)
                except ValueError:
                    pass
        elif key in ("target", "first", "continuous", "size"):
            view[key] = value
    view["action"] = " ".join(action)
    view["held_empty"] = (view["target"] == "hold" and not view["first"] and view["continuous"] in (None, "none")
                          and not view["lines"])
    return view


def read(text: str) -> dict:
    """The script as blocks: {"blocks": [{"kind", "lines", ...what that kind says}]}. The first
    block is "head", everything before the first thing the board can see (it may be empty)."""
    lines = text.splitlines(keepends=True)
    starts: dict[int, str] = {}
    for i, line in enumerate(lines):
        kind = _starts(line)
        if kind:
            starts[i] = kind
    # the comments right above a sequence or a shot go with it (a `// theme:`, a note about it)
    opens = {}
    for i, kind in starts.items():
        first = i
        if kind in ("sequence", "shot"):
            while first > 0 and first - 1 not in starts and _is_comment(lines[first - 1]):
                first -= 1
        opens[first] = (kind, i)

    blocks: list[dict] = [{"kind": "head", "lines": []}]
    for i, line in enumerate(lines):
        if i in opens:
            kind, at = opens[i]
            blocks.append({"kind": kind, "lines": [], "at": at - i})
        blocks[-1]["lines"].append(line)
    for block in blocks:
        at = block.pop("at", 0)
        kind = block["kind"]
        if kind in ("structure", "act", "beat", "duration"):
            block["value"] = _MARK.match(block["lines"][at].strip()).group(2)
        elif kind == "sequence":
            bits = block["lines"][at].rstrip()[2:].split()
            block["id"] = bits[0] if bits else ""
            block["place"] = bits[1] if len(bits) > 1 else ""
        elif kind == "shot":
            block["shot"] = _shot_view(block["lines"])
    return {"blocks": blocks}


def text_of(doc: dict) -> str:
    return "".join(line for block in doc["blocks"] for line in block["lines"])


def find_structure(name: str, own: list[dict] | tuple = ()) -> dict:
    """A built-in structure by any name it answers to, else one of `own` (own_structures: saved
    for this machine) by its exact name. SpotError when there's neither."""
    try:
        return SP.structure(name)
    except SP.SpotError:
        for st in own:
            if SP.norm(st["name"]) == SP.norm(name):
                return st
        raise


def _table(name: str | None, own: list[dict] | tuple = ()) -> tuple[str | None, dict[str, list[dict]]]:
    """The structure's own name and its beats by every name they go by; (None, {}) if it has none."""
    if not name:
        return None, {}
    try:
        st = find_structure(name, own)
    except SP.SpotError:
        return None, {}
    table: dict[str, list[dict]] = {}
    for beat in st["beats"]:
        for alias in {SP.norm(_AGAIN.sub("", n)) for n in beat["names"]}:
            table.setdefault(alias, []).append(beat)
    return st["name"], table


def _episode(head: list[str]) -> tuple[str, str]:
    for raw in head:
        if raw.startswith("= "):
            parts = raw[2:].split(None, 1)
            return (parts[0] if parts else ""), (parts[1].strip() if len(parts) > 1 else "")
    return "", ""


def outline(doc: dict, own: list[dict] | tuple = ()) -> dict:
    """{"id", "title", "structure", "structure_known", "duration", "shots", "seconds", "untimed",
    "acts": [{"act", "own", "beats": [{"beat" (None: shots before any beat), "known", "guidance",
    "block", "runs": [{"sequence", "place", "opens", "block", "shots": [shot view + "block"]}]}]}]}.

    `block` is an index into doc["blocks"]. `opens` is false for a run carrying on a sequence begun
    in an earlier beat. A beat line right under a `#` header belongs with that header's shots, as
    `// beat:` does for the score, so the sequence opens inside that beat."""
    blocks = doc["blocks"]
    named = next((b["value"] for b in blocks if b["kind"] == "structure" and b["value"]), None)
    known_name, table = _table(named, own)
    duration = next((s for b in blocks if b["kind"] == "duration" for s in [seconds_of(b["value"])] if s), None)
    head = next((b["lines"] for b in blocks if any(ln.startswith("= ") for ln in b["lines"])), [])
    ep_id, title = _episode(head)

    acts: list[dict] = []
    act_now, own_now = "", False
    pending_own: str | None = None
    seen: dict[str, int] = {}
    sequence: dict | None = None
    n_shots, total, untimed = 0, 0.0, 0

    def open_beat(name: str | None, block: int | None, entry: dict | None, act: str, own: bool) -> dict:
        if not acts or acts[-1]["act"] != act or acts[-1]["own"] != own:
            acts.append({"act": act, "own": own, "beats": []})
        beat = {"beat": name, "known": entry is not None, "guidance": (entry or {}).get("guidance", ""),
                "block": block, "runs": []}
        acts[-1]["beats"].append(beat)
        return beat

    def current() -> dict:
        if acts and acts[-1]["beats"]:
            return acts[-1]["beats"][-1]
        return open_beat(None, None, None, act_now, own_now)

    for i, block in enumerate(blocks):
        kind = block["kind"]
        if kind == "act":
            pending_own = block["value"]
        elif kind == "beat":
            name = block["value"]
            key = SP.norm(_AGAIN.sub("", name))
            options = table.get(key, [])
            nth = seen.get(key, 0)
            seen[key] = nth + 1
            entry = options[min(nth, len(options) - 1)] if options else None
            if pending_own is not None:
                act_now, own_now = pending_own, True
            elif entry is not None and entry.get("act"):
                act_now, own_now = entry["act"], False
            pending_own = None
            # the header just above, whose shots are this beat's, comes along
            carried = None
            if acts and acts[-1]["beats"] and blocks[i + 1:i + 2] and blocks[i + 1]["kind"] == "shot":
                last = acts[-1]["beats"][-1]
                if last["runs"] and not last["runs"][-1]["shots"]:
                    carried = last["runs"].pop()
                    if last["beat"] is None and not last["runs"]:
                        acts[-1]["beats"].pop()
                        if not acts[-1]["beats"]:
                            acts.pop()
            beat = open_beat(name, i, entry, act_now, own_now)
            if carried:
                beat["runs"].append(carried)
        elif kind == "sequence":
            sequence = {"id": block["id"], "place": block["place"], "block": i}
            current()["runs"].append({"sequence": block["id"], "place": block["place"], "opens": True,
                                      "block": i, "shots": []})
        elif kind == "shot":
            beat = current()
            if not beat["runs"] or (sequence and beat["runs"][-1]["sequence"] != sequence["id"]):
                beat["runs"].append({"sequence": sequence["id"] if sequence else "",
                                     "place": sequence["place"] if sequence else "", "opens": False,
                                     "block": sequence["block"] if sequence else None, "shots": []})
            beat["runs"][-1]["shots"].append({**block["shot"], "block": i})
            n_shots += 1
            if block["shot"]["seconds"] is not None:
                total += block["shot"]["seconds"]
            else:
                untimed += 1
    return {"id": ep_id, "title": title, "structure": known_name or named, "structure_known": known_name is not None,
            "duration": duration, "shots": n_shots, "seconds": round(total, 3), "untimed": untimed, "acts": acts}


# ---------------------------------------------------------------------------
# the structure's targets against what the script has
# ---------------------------------------------------------------------------
class BoardError(ValueError):
    pass


def _plain_name(name: str) -> str:
    return _AGAIN.sub("", name).strip()


def _beat_row(beat: dict | None, entry: dict | None, plain: str | None, nth: int) -> dict:
    row = dict(beat) if beat else {"beat": plain, "known": True, "block": None, "runs": []}
    shots = [s for r in row["runs"] for s in r["shots"]]
    row.update({"plain": plain, "nth": nth, "in_script": beat is not None,
                "guidance": (entry or {}).get("guidance") or row.get("guidance", ""),
                "target_shots": entry["shots"] if entry else None,
                "target_seconds": entry["seconds"] if entry else None,
                "thin": bool(entry and entry["thin"]),
                "shots": len(shots), "seconds": round(sum(s["seconds"] or 0 for s in shots), 3)})
    if entry:
        row.update({k: entry[k] for k in ("at", "point") if k in entry})
    return row


def plan(doc: dict, block: dict | None, own: list[dict] | tuple = ()) -> dict:
    """outline(doc), each beat with its target from `block` (core/blocking.py's answer, or None for
    no targets) and the structure's beats the script hasn't got yet, in the structure's order: every
    beat gains "plain" (its name as a script writes it), "nth" (which time that name comes),
    "in_script", "target_shots", "target_seconds", "thin", "shots", "seconds"; every act "shots",
    "target_shots". A beat of the script's own stays where it is, among the structure's."""
    view = outline(doc, own)
    table = [b for a in (block or {}).get("acts", []) for b in a["beats"]]
    keyed: dict[tuple[str, int], int] = {}
    nth_of: list[int] = []
    counts: dict[str, int] = {}
    for i, entry in enumerate(table):
        key = SP.norm(_plain_name(entry["beat"]))
        nth_of.append(counts.get(key, 0))
        keyed[(key, nth_of[i])] = i
        counts[key] = nth_of[i] + 1

    out: list[tuple[str, bool, dict]] = []
    next_up = 0

    def table_up_to(stop: int) -> None:
        nonlocal next_up
        while next_up < stop:
            entry = table[next_up]
            out.append((entry["act"], False, _beat_row(None, entry, _plain_name(entry["beat"]), nth_of[next_up])))
            next_up += 1

    seen: dict[str, int] = {}
    for act in view["acts"]:
        for beat in act["beats"]:
            if beat["beat"] is None:
                out.append((act["act"], act["own"], _beat_row(beat, None, None, 0)))
                continue
            plain = _plain_name(beat["beat"])
            key = SP.norm(plain)
            nth = seen.get(key, 0)
            seen[key] = nth + 1
            at = keyed.get((key, nth))
            if at is None:
                out.append((act["act"], act["own"], _beat_row(beat, None, plain, nth)))
                continue
            table_up_to(at)
            next_up = max(next_up, at + 1)
            out.append((act["act"], act["own"], _beat_row(beat, table[at], plain, nth)))
    table_up_to(len(table))

    acts: list[dict] = []
    for name, own, row in out:
        if not acts or acts[-1]["act"] != name or acts[-1]["own"] != own:
            acts.append({"act": name, "own": own, "beats": [], "shots": 0, "target_shots": 0})
        acts[-1]["beats"].append(row)
        acts[-1]["shots"] += row["shots"]
        acts[-1]["target_shots"] += row["target_shots"] or 0
    return {**view, "acts": acts, "warnings": (block or {}).get("warnings", []),
            "target_shots": (block or {}).get("shots"), "shot_seconds": (block or {}).get("shot_seconds")}


# ---------------------------------------------------------------------------
# edits: each adds or changes the blocks it means to and leaves the rest alone
# ---------------------------------------------------------------------------
def _clock(seconds: float) -> str:
    whole = max(1, round(seconds))
    h, m, s = whole // 3600, whole % 3600 // 60, whole % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _insert(doc: dict, at: int, text: str, blank_before: bool = True) -> int:
    """`text`'s blocks into the script before block `at`; how many went in. The block before ends
    its last line and, with `blank_before`, leaves a blank one."""
    made = read(text)["blocks"][1:]
    blocks = doc["blocks"]
    before = blocks[at - 1] if at > 0 else None
    if before and before["lines"]:
        if not before["lines"][-1].endswith(("\n", "\r")):
            before["lines"][-1] += "\n"
        if blank_before and before["lines"][-1].strip():
            before["lines"].append("\n")
    blocks[at:at] = made
    return len(made)


def set_marks(doc: dict, structure: str | None, duration: float | None) -> None:
    """The script's `// structure:` (only if it has none) and `// duration:` lines, under its head."""
    blocks = doc["blocks"]
    if structure and not any(b["kind"] == "structure" for b in blocks):
        _insert(doc, 1, f"// structure: {structure}\n")
    if duration is None:
        return
    line = f"// duration: {_clock(duration)}\n"
    for block in blocks:
        if block["kind"] == "duration":
            if seconds_of(block["value"]) != float(max(1, round(duration))):
                block["lines"][0] = line
                block["value"] = _clock(duration)
            return
    after = next((i + 1 for i, b in enumerate(blocks) if b["kind"] == "structure"), None)
    if after is None:
        _insert(doc, 1, line)
    else:
        _insert(doc, after, line, blank_before=False)


def _find_beat(doc: dict, plain: str, nth: int) -> int | None:
    key, seen = SP.norm(plain), 0
    for i, block in enumerate(doc["blocks"]):
        if block["kind"] == "beat" and SP.norm(_plain_name(block["value"])) == key:
            if seen == nth:
                return i
            seen += 1
    return None


def _before_its_header(blocks: list[dict], at: int) -> int:
    """From a beat line (or its `// act:`) back to what belongs in front of it: its act, and a `#`
    header right above it whose shots are that beat's."""
    beat = at + 1 if blocks[at]["kind"] == "act" else at
    if at > 0 and blocks[at - 1]["kind"] == "act":
        at -= 1
    shots_follow = beat + 1 < len(blocks) and blocks[beat + 1]["kind"] == "shot"
    if at > 0 and blocks[at - 1]["kind"] == "sequence" and shots_follow:
        at -= 1
    return at


def ensure_beat(doc: dict, plain: str, nth: int, later: list[tuple[str, int]]) -> int:
    """The block index of the beat, writing its line first if the script hasn't got it: in front of
    the first of `later` (the beats after it in the structure) that the script has, else at the end."""
    found = _find_beat(doc, plain, nth)
    if found is not None:
        return found
    blocks = doc["blocks"]
    at = len(blocks)
    for name, n in later:
        hit = _find_beat(doc, name, n)
        if hit is not None:
            at = _before_its_header(blocks, hit)
            break
    _insert(doc, at, f"// beat: {plain}\n\n")
    return at


def _end_of_beat(blocks: list[dict], beat: int) -> int:
    """Where a new shot of the beat goes: before the next beat, with its act and its header."""
    at = beat + 1
    while at < len(blocks) and blocks[at]["kind"] not in ("beat", "act"):
        at += 1
    return _before_its_header(blocks, at) if at < len(blocks) else at


def _number(block: dict) -> int | None:
    m = re.fullmatch(r"sh(\d+)", block["shot"]["id"])
    return int(m.group(1)) if m else None


def _new_shot_id(blocks: list[dict], at: int) -> str:
    """Ten past the shot before if that's clear of the next, between them if not, ten past the
    highest when they leave no room."""
    numbers = [n for b in blocks if b["kind"] == "shot" for n in [_number(b)] if n is not None]
    used = {b["shot"]["id"] for b in blocks if b["kind"] == "shot"}
    prev = next((n for b in reversed(blocks[:at]) if b["kind"] == "shot" for n in [_number(b)] if n is not None), 0)
    after = next((n for b in blocks[at:] if b["kind"] == "shot" for n in [_number(b)] if n is not None), None)
    # as wide as the script's own ids (sh0180 -> sh0185), three digits at the least
    widths = [len(m.group(1)) for i in used for m in [re.fullmatch(r"sh(\d+)", i)] if m]
    width = max([3] + widths)
    wanted = prev + 10
    if after is not None and wanted >= after:
        wanted = (prev + after) // 2 if after - prev > 1 else 0
    if not wanted or f"sh{wanted:0{width}d}" in used:
        wanted = max(numbers, default=0) + 10
    return f"sh{wanted:0{width}d}"


def _new_sequence_id(blocks: list[dict]) -> str:
    numbers = [int(m.group(1)) for b in blocks if b["kind"] == "sequence"
               for m in [re.fullmatch(r"sq(\d+)", b["id"])] if m]
    return f"sq{max(numbers, default=0) + 1:02d}"


def _stand_in(sid: str, who: list[str], seconds: float, action: str) -> str:
    lines = [f"## {sid}", "target: hold"] + ([f"who: {', '.join(who)}"] if who else [])
    lines += [f"dur: {seconds:g}", action.strip() or "Stand-in."]
    return "\n".join(lines) + "\n\n"


def add_stand_ins(doc: dict, beat: int, count: int, seconds: float, action: str,
                  who: list[str] | None = None, place: str | None = None) -> list[str]:
    """`count` held shots at the end of the beat at block `beat`; their ids. They join the sequence
    the script is in there, unless `place` is somewhere else: then a new sequence opens. BoardError
    when there's no sequence to join and no place to open one in. `who` omitted: the last shot's,
    if it's in the same sequence."""
    blocks = doc["blocks"]
    at = _end_of_beat(blocks, beat)
    current = next((b for b in reversed(blocks[:at]) if b["kind"] == "sequence"), None)
    if current is None and not place:
        # ahead of the script's first sequence: a shot has to be under one, so open one there
        place = next((b["place"] for b in blocks[at:] if b["kind"] == "sequence"), None)
    if place and (current is None or current["place"] != place):
        at += _insert(doc, at, f"# {_new_sequence_id(blocks)}  {place}\n\n")
    elif current is None:
        raise BoardError("the script has no sequence yet: choose a place for the first one")
    if who is None:
        who = []
        for block in reversed(blocks[:at]):
            if block["kind"] == "sequence":
                break
            if block["kind"] == "shot":
                who = block["shot"]["who"]
                break
    made = []
    for _ in range(count):
        sid = _new_shot_id(blocks, at)
        at += _insert(doc, at, _stand_in(sid, who, seconds, action))
        made.append(sid)
    return made


def set_place(doc: dict, block: int, place: str) -> None:
    """The location of the sequence at block `block`."""
    target = doc["blocks"][block]
    if target["kind"] != "sequence":
        raise BoardError("that isn't a sequence")
    for i, raw in enumerate(target["lines"]):
        if raw.startswith("# "):
            ending = raw[len(raw.rstrip("\r\n")):]
            target["lines"][i] = f"# {target['id']}  {place}{ending}"
            target["place"] = place
            return


def set_cast(doc: dict, block: int, who: list[str]) -> int:
    """`who:` on the sequence's empty stand-ins (never a shot someone has worked on); how many."""
    blocks = doc["blocks"]
    if blocks[block]["kind"] != "sequence":
        raise BoardError("that isn't a sequence")
    changed = 0
    for target in blocks[block + 1:]:
        if target["kind"] == "sequence":
            break
        if target["kind"] != "shot" or not target["shot"]["held_empty"]:
            continue
        keep = [ln for ln in target["lines"] if not re.match(r"^(who|cast)\s*:", ln)]
        header = next(i for i, ln in enumerate(keep) if ln.startswith("## "))
        if who:
            keep.insert(header + 1, f"who: {', '.join(who)}\n")
        target["lines"] = keep
        target["shot"] = _shot_view(keep)
        changed += 1
    return changed


def _one_line(value: str, what: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or "\n" in text or "\r" in text:
        raise BoardError(f"{what} needs to be one line of text")
    return text


def _replace_line(block: dict, is_it, line: str) -> None:
    for i, raw in enumerate(block["lines"]):
        if is_it(raw):
            block["lines"][i] = line + raw[len(raw.rstrip("\r\n")):]
            return


def set_structure(doc: dict, name: str) -> None:
    """The structure the script says it follows: its beats stay as they are and match what they
    match. Only the line changes."""
    name = _one_line(name, "A structure")
    for block in doc["blocks"]:
        if block["kind"] == "structure":
            _replace_line(block, lambda ln: _MARK.match(ln.strip()) is not None, f"// structure: {name}")
            block["value"] = name
            return
    _insert(doc, 1, f"// structure: {name}\n")


def rename_beat(doc: dict, block: int, name: str) -> None:
    """The beat line at block `block`."""
    target = doc["blocks"][block]
    if target["kind"] != "beat":
        raise BoardError("that isn't a beat")
    name = _one_line(name, "A beat")
    _replace_line(target, lambda ln: _MARK.match(ln.strip()) is not None, f"// beat: {name}")
    target["value"] = name


def add_shot_after(doc: dict, block: int, seconds: float, action: str = "", before: bool = False) -> str:
    """A held shot straight after (or `before`) the shot at block `block`, with its cast; its id."""
    blocks = doc["blocks"]
    if blocks[block]["kind"] != "shot":
        raise BoardError("that isn't a shot")
    who = blocks[block]["shot"]["who"]
    at = block if before else block + 1
    sid = _new_shot_id(blocks, at)
    _insert(doc, at, _stand_in(sid, who, seconds, action))
    return sid


def move_shot(doc: dict, block: int, target: int, after: bool) -> None:
    """The shot at block `block` to just before, or `after`, the shot at block `target`, with the
    lines that go with it. A beat's or a sequence's line stays where it is, so the shot takes on
    the sequence it lands in, and its seed with it (core/ir.stable_seed)."""
    blocks = doc["blocks"]
    moved, anchor = blocks[block], blocks[target]
    if moved["kind"] != "shot" or anchor["kind"] != "shot":
        raise BoardError("that isn't a shot")
    if moved is anchor:
        return
    if moved["lines"] and not moved["lines"][-1].endswith(("\n", "\r")):
        moved["lines"][-1] += "\n"
    if moved["lines"] and moved["lines"][-1].strip():
        moved["lines"].append("\n")
    del blocks[block]
    at = next(i for i, b in enumerate(blocks) if b is anchor) + (1 if after else 0)
    before = blocks[at - 1] if at > 0 else None
    if before and before["lines"]:
        if not before["lines"][-1].endswith(("\n", "\r")):
            before["lines"][-1] += "\n"
        if before["kind"] == "shot" and before["lines"][-1].strip():
            before["lines"].append("\n")
    blocks.insert(at, moved)


def delete_shot(doc: dict, block: int) -> None:
    """The shot at block `block` out of the script, with the lines that go with it. Its takes stay
    on disk."""
    if doc["blocks"][block]["kind"] != "shot":
        raise BoardError("that isn't a shot")
    del doc["blocks"][block]


def add_sequence_after(doc: dict, block: int, place: str, seconds: float) -> str:
    """A new sequence in `place` straight after the shot at block `block`, with one held shot; its
    id. Not in the middle of a sequence: the shots after would change sequence, and their seeds."""
    blocks = doc["blocks"]
    if blocks[block]["kind"] != "shot":
        raise BoardError("that isn't a shot")
    place = _one_line(place, "A place")
    at = block + 1
    following = next((b["kind"] for b in blocks[at:] if b["kind"] in ("shot", "sequence")), None)
    if following == "shot":
        raise BoardError("this sequence carries on after that shot: add the new one after its last shot")
    made = _insert(doc, at, f"# {_new_sequence_id(blocks)}  {place}\n\n")
    who = blocks[block]["shot"]["who"]
    return add_stand_ins_at(doc, at + made, seconds, who)


def add_stand_ins_at(doc: dict, at: int, seconds: float, who: list[str]) -> str:
    blocks = doc["blocks"]
    sid = _new_shot_id(blocks, at)
    _insert(doc, at, _stand_in(sid, who, seconds, ""))
    return sid


def add_beat_after(doc: dict, beat: int, name: str, act: str | None = None) -> int:
    """A new beat after the beat at block `beat`, opening act `act` if given; the block of its line."""
    if doc["blocks"][beat]["kind"] != "beat":
        raise BoardError("that isn't a beat")
    name = _one_line(name, "A beat")
    head = f"// act: {_one_line(act, 'An act')}\n" if act is not None else ""
    at = _end_of_beat(doc["blocks"], beat)
    made = _insert(doc, at, f"{head}// beat: {name}\n\n")
    return at + made - 1


def remove_beat(doc: dict, block: int) -> None:
    """The beat's line, and its `// act:` if it opened one of your own. Its shots stay, and join the
    beat before."""
    blocks = doc["blocks"]
    if blocks[block]["kind"] != "beat":
        raise BoardError("that isn't a beat")
    if block > 0 and blocks[block - 1]["kind"] == "act":
        del blocks[block - 1:block + 1]
    else:
        del blocks[block]


def _own_act_of(blocks: list[dict], beat: int) -> int:
    if blocks[beat]["kind"] != "beat" or beat == 0 or blocks[beat - 1]["kind"] != "act":
        raise BoardError("only an act of your own can be changed: the structure's are its own")
    return beat - 1


def rename_act(doc: dict, beat: int, name: str) -> None:
    """The act of your own that the beat at block `beat` opens."""
    target = doc["blocks"][_own_act_of(doc["blocks"], beat)]
    name = _one_line(name, "An act")
    _replace_line(target, lambda ln: _MARK.match(ln.strip()) is not None, f"// act: {name}")
    target["value"] = name


def remove_act(doc: dict, beat: int) -> None:
    """The act's line. Its beats stay and fall in with what's around them."""
    del doc["blocks"][_own_act_of(doc["blocks"], beat)]


def lay_out(doc: dict, structure: str, typical: float, own: list[dict] | tuple = ()) -> int:
    """A structure's beats laid over a script that has shots and no beat lines, each on the shot
    nearest its place in the story (spotting.layout, as the score draft's guess), above its
    sequence's header when it starts one; how many beats. An untimed shot counts as the script's
    average, or `typical`. Only the comment lines are added: the build reads the script as before."""
    blocks = doc["blocks"]
    if any(b["kind"] == "beat" for b in blocks):
        raise BoardError("this script already has beats")
    timed = [b["shot"]["seconds"] for b in blocks if b["kind"] == "shot" and b["shot"]["seconds"]]
    length = sum(timed) / len(timed) if timed else typical
    shots: list[dict] = []
    at_block: dict[str, int] = {}
    sequence, t = "", 0.0
    for i, block in enumerate(blocks):
        if block["kind"] == "sequence":
            sequence = block["id"]
        elif block["kind"] == "shot":
            seconds = block["shot"]["seconds"] or length
            shots.append({"id": block["shot"]["id"], "t": t, "d": seconds, "seq": sequence})
            at_block[block["shot"]["id"]] = i
            t += seconds
    if not shots:
        raise BoardError("this script has no shots to lay a structure over")
    st = find_structure(structure, own)
    placed = SP.layout(shots, st)
    for sid in sorted(placed, key=lambda s: at_block[s], reverse=True):
        at = at_block[sid]
        if at > 0 and blocks[at - 1]["kind"] == "sequence":
            at -= 1
        _insert(doc, at, f"// beat: {_plain_name(placed[sid])}\n", blank_before=False)
    set_structure(doc, structure)
    return len(placed)


def convert_shots(doc: dict, shots: list[str], target: str | None) -> int:
    """These shots' `target: hold` to `target` (None: the line goes, so they take the series'
    default model); shots on any other model are left alone. How many changed."""
    wanted, changed = set(shots), 0
    for block in doc["blocks"]:
        if block["kind"] != "shot" or block["shot"]["id"] not in wanted or block["shot"]["target"] != "hold":
            continue
        kept: list[str] = []
        for raw in block["lines"]:
            if re.match(r"^target\s*:", raw):
                if target is not None:
                    kept.append(f"target: {target}" + raw[len(raw.rstrip("\r\n")):])
            else:
                kept.append(raw)
        block["lines"] = kept
        block["shot"] = _shot_view(kept)
        changed += 1
    return changed


# ---------------------------------------------------------------------------
# a shot split in two, two shots merged (docs/SPLITTING.md)
# ---------------------------------------------------------------------------

SPLIT_NOTE = "// split from {sid}: give it its own action"
_SPLIT_NOTE = re.compile(r"^//\s*split from \S+: give it its own action\s*$")
_ALIGN_DUR = re.compile(r"^(//\s*dur:\s*)([\d.]+)(.*)$")
_WINDOW = re.compile(r"^([\d.]+)\s*-\s*([\d.]+)$")


def _nl(raw: str) -> str:
    return raw[len(raw.rstrip("\r\n")):] or "\n"


def _secs(v: float) -> str:
    return f"{round(v, 3):g}"


def _header_at(lines: list[str]) -> int:
    return next(i for i, ln in enumerate(lines) if ln.startswith("## "))


def _key(line: str) -> tuple[str | None, str]:
    """A shot line's key (one the script reads) and its value; (None, "") for any other line."""
    m = _FIELD.match(line.strip())
    return (m.group(1), m.group(2).strip()) if m and m.group(1) in META_KEYS else (None, "")


def is_dialogue(line: str) -> bool:
    """Whether a script line is a line of dialogue (`DAD (singing): Bait your hook`)."""
    s = line.rstrip("\r\n")
    return bool(_DIALOGUE.match(s)) and _key(s)[0] is None


def shot_block(doc: dict, sid: str) -> int:
    """The block of shot `sid`; BoardError when the script has none."""
    for i, b in enumerate(doc["blocks"]):
        if b["kind"] == "shot" and b["shot"]["id"] == sid:
            return i
    raise BoardError(f"the script has no shot {sid}")


def dialogue_of(doc: dict, block: int) -> list[str]:
    """A shot's lines of dialogue, in order, as written."""
    return [ln.rstrip("\r\n") for ln in doc["blocks"][block]["lines"] if is_dialogue(ln)]


def split_shot(doc: dict, block: int, seconds: float, total: float,
               dialogue: list | None = None) -> str:
    """The shot at block `block` in two at `seconds` from its start (of `total`); the new shot's
    id. The left keeps its id and everything it says, and ends at the split; the new one goes
    straight after with the left's lines copied but for its time (`dur:`, the `audio:` window,
    an align `// dur:`), keyframes (`first:` stays left unless the shot is held, `last:` goes
    right), `continuous:` (left only), the comments above the shot and in it (left only), and
    the dialogue: `dialogue` says for each line, in order, "left", "right" or (left text, right
    text) for a line divided between them; None keeps them all on the left. The new shot's
    action is under SPLIT_NOTE."""
    blocks = doc["blocks"]
    b = blocks[block]
    if b["kind"] != "shot":
        raise BoardError("that isn't a shot")
    if not (0 < seconds < total):
        raise BoardError(f"a split is inside the shot: between 0 and {_secs(total)} s")
    sid = b["shot"]["id"]
    held = b["shot"]["target"] == "hold"
    rest = total - seconds
    lines = b["lines"]
    h = _header_at(lines)
    left: list[str] = lines[:h + 1]
    new_id = _new_shot_id(blocks, block + 1)
    right: list[str] = [f"## {new_id}\n"]
    has_time = False
    di = 0
    noted = False
    for raw in lines[h + 1:]:
        st = raw.strip()
        nl = _nl(raw)
        if is_dialogue(raw):
            way = dialogue[di] if dialogue and di < len(dialogue) else "left"
            di += 1
            if way == "right":
                right.append(raw)
            elif isinstance(way, (list, tuple)):
                left.append(way[0] + nl)
                right.append(way[1] + nl)
            else:
                left.append(raw)
            continue
        if st.startswith("//"):
            m = _ALIGN_DUR.match(st)
            if m:
                left.append(f"{m.group(1)}{_secs(seconds)}{m.group(3)}{nl}")
                right.append(f"{m.group(1)}{_secs(rest)}{m.group(3)}{nl}")
            elif not _SPLIT_NOTE.match(st):
                left.append(raw)
            continue
        key, val = _key(raw)
        if key in ("dur", "duration"):
            has_time = True
            left.append(f"{key}: {_secs(seconds)}{nl}")
            right.append(f"{key}: {_secs(rest)}{nl}")
        elif key == "audio" and _WINDOW.match(val):
            has_time = True
            w = _WINDOW.match(val)
            a, z = float(w.group(1)), float(w.group(2))
            cut = a + seconds
            left.append(f"audio: {a:.3f}-{cut:.3f}{nl}")
            right.append(f"audio: {cut:.3f}-{z:.3f}{nl}")
        elif key == "first":
            left.append(raw)
            if held:
                right.append(raw)
        elif key == "last":
            right.append(raw)
        elif key in ("continuous", "overlap", "cold_open"):
            left.append(raw)
        elif key:
            left.append(raw)
            right.append(raw)
        elif st:
            # the action: the new shot's starts as the left's, marked as wanting its own
            left.append(raw)
            if not noted:
                right.append(SPLIT_NOTE.format(sid=sid) + "\n")
                noted = True
            right.append(raw)
        else:
            left.append(raw)
            right.append(raw)
    if not has_time:
        left.insert(h + 1, f"dur: {_secs(seconds)}\n")
        right.insert(1, f"dur: {_secs(rest)}\n")
    while len(right) > 1 and not right[-1].strip():
        right.pop()
    b["lines"] = left
    b["shot"] = _shot_view(left)
    _insert(doc, block + 1, "".join(right) + "\n")
    return new_id


def next_shot(doc: dict, block: int) -> int:
    """The block of the shot after the one at `block`; BoardError when there's none, or a
    sequence, a beat or an act starts between them."""
    for j in range(block + 1, len(doc["blocks"])):
        kind = doc["blocks"][j]["kind"]
        if kind == "shot":
            return j
        if kind == "sequence":
            raise BoardError("the next shot is in another sequence: shots merge inside one")
        if kind in ("beat", "act"):
            raise BoardError("a beat starts at the next shot: remove its beat line first")
    raise BoardError("it's the script's last shot")


def own_action(doc: dict, block: int) -> str:
    """A shot's action as written, or "" while it's still a split's copy (under SPLIT_NOTE)."""
    lines = doc["blocks"][block]["lines"]
    if any(_SPLIT_NOTE.match(ln.strip()) for ln in lines):
        return ""
    return doc["blocks"][block]["shot"]["action"]


def merge_shots(doc: dict, block: int, total: float) -> str:
    """The shot at block `block` and the one after it as one, the first's, `total` seconds long:
    its `dur:` and `audio:` window run to the second's end, its `last:` is the second's, and the
    second's dialogue goes after its own. Everything else the second said goes, with its block.
    The second's id."""
    blocks = doc["blocks"]
    if blocks[block]["kind"] != "shot":
        raise BoardError("that isn't a shot")
    nxt = next_shot(doc, block)
    a, b = blocks[block], blocks[nxt]
    later = b["lines"][_header_at(b["lines"]) + 1:]
    their_lines = [ln if ln.endswith(("\n", "\r")) else ln + "\n" for ln in later if is_dialogue(ln)]
    their_last = next((ln for ln in later if _key(ln)[0] == "last"), None)
    their_end = None
    for ln in later:
        key, val = _key(ln)
        if key == "audio" and _WINDOW.match(val):
            their_end = float(_WINDOW.match(val).group(2))
    lines = a["lines"]
    h = _header_at(lines)
    out: list[str] = lines[:h + 1]
    has_time = False
    for raw in lines[h + 1:]:
        st = raw.strip()
        nl = _nl(raw)
        key, val = _key(raw)
        am = _ALIGN_DUR.match(st)
        if am:
            out.append(f"{am.group(1)}{_secs(total)}{am.group(3)}{nl}")
        elif key in ("dur", "duration"):
            has_time = True
            out.append(f"{key}: {_secs(total)}{nl}")
        elif key == "audio" and _WINDOW.match(val):
            has_time = True
            start = float(_WINDOW.match(val).group(1))
            end = their_end if their_end is not None else start + total
            out.append(f"audio: {start:.3f}-{end:.3f}{nl}")
        elif key != "last":                              # the second's goes in, below
            out.append(raw)
    if not has_time:
        out.insert(h + 1, f"dur: {_secs(total)}\n")
    if their_last:
        out.insert(h + 1, their_last if their_last.endswith(("\n", "\r")) else their_last + "\n")
    mine = [i for i, ln in enumerate(out) if is_dialogue(ln)]
    if their_lines and mine:
        # a line a split divided ("DAD: four" / "DAD: five six.") is one again
        last, first = out[mine[-1]], their_lines[0]
        sp_a, _, said_a = last.rstrip("\r\n").partition(":")
        sp_b, _, said_b = first.rstrip("\r\n").partition(":")
        if sp_a.strip() == sp_b.strip() and said_a.strip() and not re.search(r"[.!?…;:\"'”)\]-]$", said_a.strip()):
            out[mine[-1]] = f"{sp_a}: {said_a.strip()} {said_b.strip()}" + _nl(last)
            their_lines = their_lines[1:]
    if their_lines:
        at = mine[-1] + 1 if mine else len(out)
        if not mine:
            while at > h + 1 and not out[at - 1].strip():
                at -= 1
        if not out[at - 1].endswith(("\n", "\r")):
            out[at - 1] += "\n"
        out[at:at] = their_lines
    a["lines"] = out
    a["shot"] = _shot_view(out)
    gone = b["shot"]["id"]
    del blocks[nxt]
    return gone

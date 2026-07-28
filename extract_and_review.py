"""Extract numbered announcement sections from a weekly church bulletin PDF,
then run an interactive terminal review before handing them off for slide generation.
"""
import json
import os
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field

import fitz

RED_MIN_R = 150
RED_MAX_GB = 100
BOLD_FLAG = 2 ** 4

NUMBERING_RE = re.compile(r"^(?P<num>\d+(?:\.\d+)+|\d+\.)\s*(?P<title>.*)$")
LETTERED_RE = re.compile(r"^[a-z]\)\s")
DATE_BANNER_RE = re.compile(r"^ANNOUNCEMENTS\s+(?P<date>.+)$", re.IGNORECASE)
BULLET_CHARS = {"•", "-", "–", "*"}
SUB_LABEL_MAX_LEN = 90


@dataclass
class Section:
    id: int
    number: str
    title: str
    body: str
    source: str = "pdf"
    include: bool = True


def _is_reddish(color):
    r = (color >> 16) & 255
    g = (color >> 8) & 255
    b = color & 255
    return r >= RED_MIN_R and g <= RED_MAX_GB and b <= RED_MAX_GB


def _is_bold(span):
    return bool(span["flags"] & BOLD_FLAG) or "Bold" in span.get("font", "")


def _line_record(page_no, line, line_h_hint):
    spans = line["spans"]
    text = "".join(s["text"] for s in spans).strip()
    s0 = spans[0]
    x0, y0, x1, y1 = line["bbox"]
    return {
        "page": page_no,
        "text": text,
        "bold": _is_bold(s0),
        "reddish": _is_reddish(s0["color"]),
        "bbox": (x0, y0, x1, y1),
        "height": max(y1 - y0, line_h_hint),
    }


def _load_lines(pdf_path):
    doc = fitz.open(pdf_path)
    lines = []
    tables_by_page = {}
    for page_no, page in enumerate(doc):
        try:
            tabs = page.find_tables()
            page_tables = []
            for t in tabs.tables:
                try:
                    rows = t.extract()
                except Exception:
                    continue
                page_tables.append({"bbox": t.bbox, "rows": rows, "emitted": False})
            tables_by_page[page_no] = page_tables
        except Exception:
            tables_by_page[page_no] = []

        d = page.get_text("dict")
        for block in d["blocks"]:
            if "lines" not in block:
                continue
            for line in block["lines"]:
                rec = _line_record(page_no, line, 11.0)
                if rec["text"]:
                    lines.append(rec)
    return lines, tables_by_page


def _merge_bullets(lines):
    """Fold a standalone bullet-marker line into the line that follows it,
    tagging the merged line as a bullet item."""
    merged = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line["text"] in BULLET_CHARS and i + 1 < len(lines):
            nxt = dict(lines[i + 1])
            nxt["is_bullet"] = True
            merged.append(nxt)
            i += 2
        else:
            line = dict(line)
            line.setdefault("is_bullet", False)
            merged.append(line)
            i += 1
    return merged


def _bbox_in_table(bbox, table_bbox, margin=2.0):
    x0, y0, x1, y1 = bbox
    tx0, ty0, tx1, ty1 = table_bbox
    cy = (y0 + y1) / 2
    cx = (x0 + x1) / 2
    return (tx0 - margin) <= cx <= (tx1 + margin) and (ty0 - margin) <= cy <= (ty1 + margin)


def _flatten_table_rows(table):
    rows = table["rows"]
    out = []
    for row in rows:
        cells = [c.strip() if c else "" for c in row]
        if len(cells) < 2:
            continue
        if cells[1].lower() == "name":
            continue  # header row
        num, name = cells[0], cells[1]
        rest = " — ".join(c for c in cells[2:] if c)
        label = f"{name} — {rest}" if rest else name
        out.append(f"{num}. {label}" if num else label)
    return out


class _Accumulator:
    """Builds a section's body as an ordered list of (text, kind) entries,
    where kind is 'para' (flowing paragraph, wraps get space-joined) or
    'bullet' (its own line, tight spacing with neighboring bullets)."""

    def __init__(self):
        self.entries = []
        self.last_bbox = None
        self.last_page = None

    def add(self, text, kind, bbox=None, page=None):
        text = text.strip()
        if not text:
            return
        if kind == "para" and self.entries and self.entries[-1][1] == "para" \
                and not self._is_new_paragraph(bbox, page):
            prev_text, _ = self.entries[-1]
            self.entries[-1] = (f"{prev_text} {text}", "para")
        else:
            self.entries.append((text, kind))
        self.last_bbox = bbox
        self.last_page = page

    def _is_new_paragraph(self, bbox, page):
        if bbox is None or self.last_bbox is None:
            return False
        if page != self.last_page:
            return False  # cross-page: default to continuation
        gap = bbox[1] - self.last_bbox[3]
        return gap > self.last_bbox[3] - self.last_bbox[1] and gap > 1.6 * 11.0

    def render(self):
        out = []
        for i, (text, kind) in enumerate(self.entries):
            if i == 0:
                out.append(text)
            else:
                prev_kind = self.entries[i - 1][1]
                sep = "\n" if kind == "bullet" and prev_kind == "bullet" else "\n\n"
                out.append(sep + text)
        return "".join(out)


def group_into_sections(lines, tables_by_page):
    lines = _merge_bullets(lines)

    sections = []
    current = None
    acc = None
    next_id = [1]

    def open_section(number, title):
        nonlocal current, acc
        s = Section(id=next_id[0], number=number, title=title.strip(), body="")
        next_id[0] += 1
        current = s
        acc = _Accumulator()
        sections.append(s)

    def close_section():
        if current is not None:
            current.body = acc.render()

    for line in lines:
        page_no = line["page"]
        bbox = line["bbox"]
        text = line["text"]

        table_hit = None
        for table in tables_by_page.get(page_no, []):
            if _bbox_in_table(bbox, table["bbox"]):
                table_hit = table
                break
        if table_hit is not None:
            if not table_hit["emitted"]:
                table_hit["emitted"] = True
                if current is not None:
                    for row_text in _flatten_table_rows(table_hit):
                        acc.add(row_text, "bullet", bbox, page_no)
            continue

        m = NUMBERING_RE.match(text)
        if line["reddish"] and line["bold"] and m:
            close_section()
            open_section(m.group("num"), m.group("title"))
            continue

        if line["bold"] and not line["reddish"] and not m and len(text) <= SUB_LABEL_MAX_LEN:
            close_section()
            open_section("", text)
            continue

        if current is None:
            continue  # stray text before the first heading; ignore

        if line.get("is_bullet"):
            acc.add(text, "bullet", bbox, page_no)
        elif LETTERED_RE.match(text):
            acc.add(text, "para_break", bbox, page_no)
            acc.entries[-1] = (acc.entries[-1][0], "para")
        else:
            acc.add(text, "para", bbox, page_no)

    close_section()
    return sections


def _title_case_word(word):
    m = re.match(r"^(\d+)([A-Za-z]*)$", word)
    if m:
        return m.group(1) + m.group(2).lower()
    return word.capitalize()


def extract_date_banner(lines):
    for line in lines:
        m = DATE_BANNER_RE.match(line["text"].strip())
        if m:
            date = m.group("date").strip()
            date = re.sub(r"\s+", " ", date)
            words = date.split(" ")
            title_cased = " ".join(_title_case_word(w) for w in words)
            return f"Announcements — {title_cased}"
    return "Announcements"


def extract_sections(pdf_path):
    lines, tables_by_page = _load_lines(pdf_path)
    date_title = extract_date_banner(lines)

    # Skip everything before the "ANNOUNCEMENTS ..." banner line (boilerplate
    # Mission/Method/Vision text) and the banner line itself.
    start = 0
    for i, line in enumerate(lines):
        if DATE_BANNER_RE.match(line["text"].strip()):
            start = i + 1
            break
    lines = lines[start:]

    if not lines:
        raise ValueError(
            "no content found after the 'ANNOUNCEMENTS ...' banner — check that the "
            "bulletin format matches expectations"
        )

    sections = group_into_sections(lines, tables_by_page)

    if not any(s.number for s in sections):
        raise ValueError(
            "no numbered sections found in PDF — check that the bulletin format "
            "matches expectations (red, bold, numbered headings)"
        )

    return date_title, sections


# --------------------------------------------------------------------------
# Interactive review
# --------------------------------------------------------------------------

def _save_snapshot(path, date_title, sections):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"date_title": date_title, "sections": [asdict(s) for s in sections]}, f, indent=2)
    except OSError as e:
        print(f"(warning: could not write review snapshot: {e})")


def load_sections_json(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    sections = [Section(**s) for s in data["sections"]]
    return data["date_title"], sections


def _render_state(date_title, sections):
    lines = [f"=== Bulletin Review — {date_title} ===", ""]
    included = 0
    empty = 0
    skipped = 0
    for i, s in enumerate(sections, start=1):
        flags = []
        if not s.body.strip():
            flags.append("⚠ EMPTY BODY")
            empty += 1
        if not s.include:
            flags.append("⊘ SKIPPED")
            skipped += 1
        else:
            included += 1
        flag_str = ("   " + " ".join(flags)) if flags else ""
        num = f"#{s.number}" if s.number else ""
        title = s.title if s.title else "(untitled)"
        body_info = f"({len(s.body)} chars body)" if s.body.strip() else ""
        lines.append(f"[{i:>2}] {num:<6} {title[:55]:<55} {body_info}{flag_str}")
    lines.append("")
    lines.append(f"{len(sections)} sections, {included} included, {skipped} skipped, {empty} flagged empty-body")
    lines.append("")
    lines.append("Commands: v N | e N (title) | b N (body) | d N | m N M | r N->P")
    lines.append("          s N (skip/unskip) | a (add) | c (confirm) | q (quit) | ? (help)")
    return "\n".join(lines)


HELP_TEXT = """
Commands:
  v N        view the full title + body of entry N
  e N        edit the title of entry N (inline)
  b N        edit the body of entry N (opens $EDITOR, falls back to inline multi-line input)
  d N        delete entry N entirely
  m N M      merge entry M into entry N, then delete M
  r N->P     move entry N to position P
  s N        toggle skip on entry N (reversible, stays visible)
  a          add a new manual entry
  c          confirm the current list and proceed to slide generation
  q          quit without generating slides
  ?          show this help
"""


def _edit_body_via_editor(current_text):
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="bulletin_body_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(current_text)
        editor = os.environ.get("EDITOR", "nano")
        try:
            subprocess.call([editor, path])
        except FileNotFoundError:
            print(f"(editor '{editor}' not found; falling back to inline input)")
            return _edit_body_inline(current_text)
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _edit_body_inline(current_text):
    print("Enter new body text. Finish with a line containing only 'END'.")
    print(f"[current body was: {current_text[:80]!r}...]" if current_text else "[current body was empty]")
    collected = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == "END":
            break
        collected.append(line)
    return "\n".join(collected).strip()


def _prompt_int(raw, count):
    try:
        n = int(raw)
    except ValueError:
        return None
    if not (1 <= n <= count):
        return None
    return n


def run_review(sections, date_title, snapshot_path="review_state.json"):
    next_id = max((s.id for s in sections), default=0) + 1

    while True:
        print()
        print(_render_state(date_title, sections))
        try:
            raw = input("> ").strip()
        except EOFError:
            raw = "q"

        if not raw:
            continue

        parts = raw.split(maxsplit=1)
        cmd = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""

        if cmd == "?":
            print(HELP_TEXT)

        elif cmd == "v":
            n = _prompt_int(rest, len(sections))
            if n is None:
                print("Usage: v N (N must be a valid entry number)")
                continue
            s = sections[n - 1]
            print(f"\n--- #{n}: {s.title} ({s.number or 'no number'}) ---")
            print(s.body if s.body.strip() else "(empty body)")

        elif cmd == "e":
            n = _prompt_int(rest, len(sections))
            if n is None:
                print("Usage: e N")
                continue
            s = sections[n - 1]
            new_title = input(f"New title [{s.title}]: ").strip()
            if new_title:
                s.title = new_title
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "b":
            n = _prompt_int(rest, len(sections))
            if n is None:
                print("Usage: b N")
                continue
            s = sections[n - 1]
            s.body = _edit_body_via_editor(s.body)
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "d":
            n = _prompt_int(rest, len(sections))
            if n is None:
                print("Usage: d N")
                continue
            confirm = input(f"Delete entry {n} ({sections[n-1].title!r})? [y/N] ").strip().lower()
            if confirm == "y":
                sections.pop(n - 1)
                _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "m":
            m = re.match(r"(\d+)\s+(\d+)", rest)
            if not m:
                print("Usage: m N M")
                continue
            n, mm = int(m.group(1)), int(m.group(2))
            if not (1 <= n <= len(sections)) or not (1 <= mm <= len(sections)) or n == mm:
                print("Invalid entry numbers for merge.")
                continue
            target = sections[n - 1]
            other = sections[mm - 1]
            target.title = f"{target.title} / {other.title}"
            target.body = "\n\n".join(t for t in (target.body, other.body) if t.strip())
            sections.pop(mm - 1)
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "r":
            m = re.match(r"(\d+)\s*->\s*(\d+)", rest)
            if not m:
                print("Usage: r N->P")
                continue
            n, p = int(m.group(1)), int(m.group(2))
            if not (1 <= n <= len(sections)) or not (1 <= p <= len(sections)):
                print("Invalid entry numbers for reorder.")
                continue
            sections.insert(p - 1, sections.pop(n - 1))
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "s":
            n = _prompt_int(rest, len(sections))
            if n is None:
                print("Usage: s N")
                continue
            sections[n - 1].include = not sections[n - 1].include
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "a":
            title = input("Title: ").strip()
            body = _edit_body_via_editor("")
            sections.append(Section(id=next_id, number="", title=title, body=body, source="manual"))
            next_id += 1
            _save_snapshot(snapshot_path, date_title, sections)

        elif cmd == "c":
            confirmed = [s for s in sections if s.include]
            print(f"\n{len(confirmed)} section(s) will become slides.")
            final = input("Confirm and generate? [y/N] ").strip().lower()
            if final == "y":
                _save_snapshot(snapshot_path, date_title, sections)
                return date_title, confirmed

        elif cmd == "q":
            final = input("Discard all review progress and quit? [y/N] ").strip().lower()
            if final == "y":
                return date_title, None

        else:
            print(f"Unrecognized command: {cmd!r}. Type ? for help.")

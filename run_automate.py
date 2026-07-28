"""Generate a styled PowerPoint deck from a set of reviewed bulletin sections.

Usage:
    python run_automate.py [--pdf PATH] [--template PATH] [--out PATH] [--sections-json PATH]
    python run_automate.py --template PATH --describe-template
"""
import argparse
import copy
import io
import os
import re
from dataclasses import dataclass

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

import extract_and_review as ex

DEFAULT_PDF = "samples/NCSDAC Bulletin 25.07.2026.pdf"
DEFAULT_TEMPLATE = "samples/NCSDA Announcment Church Template Updated(1).pptx"

BODY_FONT_STEPS = [44, 36, 30, 26, 22]  # points; matches the template's default 44pt


class TemplateShapeError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------

@dataclass
class FontStyle:
    """Any field left None means "inherit whatever the template already has"."""
    family: str | None = None
    size_pt: float | None = None
    color_rgb: tuple[int, int, int] | None = None


@dataclass
class BackgroundImage:
    blob: bytes
    left: int
    top: int
    width: int
    height: int


@dataclass
class GenerationOptions:
    title_slide_index: int | None = None       # 0-indexed; None = auto-detect
    reference_slide_index: int | None = None   # 0-indexed; None = auto-detect
    background_image_path: str | None = None   # explicit override, wins over detection
    skip_background: bool = False              # proceed with no background image at all
    title_font: FontStyle | None = None
    body_font: FontStyle | None = None


# --------------------------------------------------------------------------
# Template shape locators (by shape kind/position, not raw index, so a
# re-saved or refreshed template doesn't silently break generation)
# --------------------------------------------------------------------------

def find_gradient_rect(slide):
    for shape in slide.shapes:
        if shape.shape_type != MSO_SHAPE_TYPE.AUTO_SHAPE:
            continue
        try:
            is_gradient = shape.fill.type == MSO_FILL_TYPE.GRADIENT
        except (ValueError, TypeError):
            continue
        if is_gradient:
            return shape
    return None


def find_text_boxes(slide):
    """Free textboxes or any placeholder that carries its own text frame --
    broadened from "TEXT_BOX only" so templates built from placeholders
    instead of free shapes are still detected."""
    boxes = [
        s for s in slide.shapes
        if s.has_text_frame and (s.shape_type == MSO_SHAPE_TYPE.TEXT_BOX or s.is_placeholder)
    ]
    return sorted(boxes, key=lambda s: s.top)


def find_background_shape(slide):
    """Largest Picture shape on the slide, or None if there isn't one."""
    pics = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    return max(pics, key=lambda p: p.width * p.height) if pics else None


def find_background_fill_image(slide):
    """Bytes of a "Format Background > Picture Fill" image, or None.

    Read straight from the slide's own <p:bg> XML rather than python-pptx's
    `slide.background.fill` -- that property is a destructive lazyproperty
    that converts an inherited background into an explicit NoFill the
    moment it's read, which would corrupt an otherwise-untouched template.
    """
    bg = slide._element.cSld.find(qn("p:bg"))
    if bg is None:
        return None
    blip = bg.find(qn("p:bgPr") + "/" + qn("a:blipFill") + "/" + qn("a:blip"))
    if blip is None:
        return None
    rId = blip.get(qn("r:embed"))
    if not rId:
        return None
    return slide.part.related_part(rId).blob


def find_decoration_shapes(slide):
    """Every shape on the slide that is neither the background picture nor
    a text box -- generalizes the old gradient-rectangle-only cloning so
    arbitrary decoration (badges, banners, etc.) is preserved regardless of
    the template's visual style.

    Shapes are matched by `shape_id` (the `cNvPr@id` attribute baked into
    the XML), not Python object identity -- python-pptx hands back a fresh
    wrapper instance (and lxml a fresh element proxy) on every access, and
    those proxies can be garbage-collected and have their `id()` reused by
    a later, unrelated object, so `id(shape)`/`id(shape._element)` are both
    unsafe to use as a stable key across separate scans of the same slide.
    """
    text_ids = {s.shape_id for s in find_text_boxes(slide)}
    bg_shape = find_background_shape(slide)
    bg_id = bg_shape.shape_id if bg_shape is not None else None
    return [s for s in slide.shapes if s.shape_id != bg_id and s.shape_id not in text_ids]


def detect_background(slide):
    """Try shape-based, then fill-based background detection on one slide."""
    shape = find_background_shape(slide)
    if shape is not None:
        return BackgroundImage(shape.image.blob, shape.left, shape.top, shape.width, shape.height)
    blob = find_background_fill_image(slide)
    if blob is not None:
        slide_prs = slide.part.package.presentation_part.presentation
        return BackgroundImage(blob, 0, 0, slide_prs.slide_width, slide_prs.slide_height)
    return None


def resolve_background(title_slide, ref_slide, override_path=None, skip=False):
    """Order: skip flag > explicit file override > detect on title slide >
    detect on reference slide > None (caller decides how to handle that)."""
    if skip:
        return None
    if override_path:
        with open(override_path, "rb") as fh:
            blob = fh.read()
        prs = title_slide.part.package.presentation_part.presentation
        return BackgroundImage(blob, 0, 0, prs.slide_width, prs.slide_height)
    for slide in (title_slide, ref_slide):
        bg = detect_background(slide)
        if bg is not None:
            return bg
    return None


def _score_title_slide(slide):
    boxes = find_text_boxes(slide)
    if not (1 <= len(boxes) <= 2):
        return None
    has_bg = find_background_shape(slide) is not None or find_background_fill_image(slide) is not None
    return (2 if has_bg else 0) - len(slide.shapes)


def auto_detect_title_slide_index(prs):
    scored = []
    for i, slide in enumerate(prs.slides):
        score = _score_title_slide(slide)
        if score is not None:
            scored.append((score, i))
    if not scored:
        raise TemplateShapeError(
            "no suitable title slide found in template (need a slide with 1-2 text boxes)"
        )
    return max(scored, key=lambda pair: (pair[0], -pair[1]))[1]


def find_title_slide(prs, index_override=None):
    if len(prs.slides) == 0:
        raise TemplateShapeError("template has no slides")
    if index_override is not None:
        if not (0 <= index_override < len(prs.slides)):
            raise TemplateShapeError(
                f"title slide index {index_override + 1} out of range "
                f"(template has {len(prs.slides)} slide(s))"
            )
        return prs.slides[index_override]
    return prs.slides[auto_detect_title_slide_index(prs)]


def _score_reference_slide(slide):
    boxes = find_text_boxes(slide)
    if len(boxes) < 2:
        return None
    decorations = find_decoration_shapes(slide)
    score = 0
    if decorations:
        score += 2
        if find_gradient_rect(slide) is not None:
            score += 1  # soft preference retained for the original banner style
    return score


def auto_detect_reference_slide_index(prs):
    scored = []
    for i, slide in enumerate(prs.slides):
        score = _score_reference_slide(slide)
        if score is not None:
            scored.append((score, i))
    if not scored:
        raise TemplateShapeError(
            "no content-style reference slide found in template "
            "(expected a slide with 2+ text boxes)"
        )
    return max(scored, key=lambda pair: (pair[0], -pair[1]))[1]


def find_content_reference_slide(prs, index_override=None):
    if index_override is not None:
        if not (0 <= index_override < len(prs.slides)):
            raise TemplateShapeError(
                f"reference slide index {index_override + 1} out of range "
                f"(template has {len(prs.slides)} slide(s))"
            )
        slide = prs.slides[index_override]
        if len(find_text_boxes(slide)) < 2:
            raise TemplateShapeError(
                f"slide {index_override + 1} does not have 2 or more text boxes"
            )
        return slide
    return prs.slides[auto_detect_reference_slide_index(prs)]


def find_blank_layout(prs):
    for layout in prs.slide_layouts:
        if layout.name.strip().lower() == "blank":
            return layout
    return min(prs.slide_layouts, key=lambda l: len(l.placeholders))


# --------------------------------------------------------------------------
# Slide construction
# --------------------------------------------------------------------------

def strip_all_slides(prs):
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        rId = sldId.get(qn("r:id"))
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)


def new_blank_slide(prs, blank_layout):
    slide = prs.slides.add_slide(blank_layout)
    for ph in list(slide.placeholders):
        ph._element.getparent().remove(ph._element)
    return slide


def add_shared_background(slide, bg_bytes, left, top, width, height):
    slide.shapes.add_picture(io.BytesIO(bg_bytes), left, top, width, height)


def clone_shape(slide, template_shape, source_part=None):
    """Deep-copy a shape's XML into a new slide, re-pointing any embedded
    image relationship (<a:blip r:embed>) at a fresh relationship on the
    destination slide part -- a straight XML copy would otherwise carry a
    stale rId that doesn't exist there, breaking pictures inside cloned
    decoration shapes."""
    new_el = copy.deepcopy(template_shape._element)
    source_part = source_part or template_shape.part
    for blip in new_el.iter(qn("a:blip")):
        old_rId = blip.get(qn("r:embed"))
        if not old_rId:
            continue
        blob = source_part.related_part(old_rId).blob
        _, new_rId = slide.part.get_or_add_image_part(io.BytesIO(blob))
        blip.set(qn("r:embed"), new_rId)
    slide.shapes._spTree.append(new_el)
    return slide.shapes[-1]


# --------------------------------------------------------------------------
# Text injection
# --------------------------------------------------------------------------

def set_single_run_text(shape, text):
    tf = shape.text_frame
    p = tf.paragraphs[0]
    if not p.runs:
        return
    p.runs[0].text = text
    for extra in p.runs[1:]:
        extra._r.getparent().remove(extra._r)


def fix_autofit(shape):
    """Template uses spAutoFit (box grows to fit text); switch to normAutofit
    so PowerPoint shrinks variable-length bulletin text to fit instead."""
    bodyPr = shape.text_frame._txBody.find(qn("a:bodyPr"))
    for tag in ("a:spAutoFit", "a:noAutofit", "a:normAutofit"):
        el = bodyPr.find(qn(tag))
        if el is not None:
            bodyPr.remove(el)
    bodyPr.append(OxmlElement("a:normAutofit"))


def split_body_paragraphs(text):
    if not text or not text.strip():
        return [""]
    lines = []
    for para in text.split("\n\n"):
        for line in para.split("\n"):
            line = line.strip()
            if line:
                lines.append(line)
    return lines or [""]


def set_multiparagraph_body(shape, lines):
    """Clone the template's one <a:p> once per line -- paragraph-per-line,
    not literal '\\n' in a run, since OOXML doesn't render '\\n' as a break.
    Each clone already carries the correct pPr/rPr inheritance."""
    tf = shape.text_frame
    body_el = tf._txBody
    p_template = tf.paragraphs[0]._p
    for i, text in enumerate(lines):
        p_el = p_template if i == 0 else copy.deepcopy(p_template)
        if i > 0:
            body_el.append(p_el)
        runs = p_el.findall(qn("a:r"))
        if not runs:
            continue
        runs[0].find(qn("a:t")).text = text
        for extra in runs[1:]:
            p_el.remove(extra)


def shrink_to_fit(shape, lines):
    """Pre-computed font-size step-down so headless previews (which don't
    compute normAutofit's scale the way PowerPoint does on open) still look
    reasonable. Heuristic, not pixel-perfect -- the human already reviewed
    the text, and PowerPoint will further correct this on open."""
    box_height_pt = shape.height / 12700
    box_width_pt = shape.width / 12700
    chosen = BODY_FONT_STEPS[0]
    for size in BODY_FONT_STEPS:
        chars_per_line = max(box_width_pt / (size * 0.52), 1)
        line_height_pt = size * 1.2
        capacity_lines = max(int(box_height_pt / line_height_pt), 1)
        needed_lines = sum(max(1, -(-len(line) // int(chars_per_line))) for line in lines) if lines else 1
        chosen = size
        if needed_lines <= capacity_lines:
            break
    if chosen != BODY_FONT_STEPS[0]:
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(chosen)


def apply_font_style(shape, font_style):
    """Overlay explicit user choices on top of the inherited template
    formatting. Any field left None on `font_style` (or `font_style` itself
    being None) leaves that aspect exactly as the cloned template shape had
    it -- this is what makes "use the template's default" the default."""
    if font_style is None:
        return
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            if font_style.family:
                r.font.name = font_style.family
            if font_style.size_pt:
                r.font.size = Pt(font_style.size_pt)
            if font_style.color_rgb:
                r.font.color.rgb = RGBColor(*font_style.color_rgb)


# --------------------------------------------------------------------------
# Template inspection (shared by CLI --describe-template and the GUI)
# --------------------------------------------------------------------------

def describe_slide(slide):
    boxes = find_text_boxes(slide)
    return {
        "title_text": boxes[0].text_frame.text if boxes else None,
        "body_text": boxes[1].text_frame.text if len(boxes) > 1 else None,
        "text_box_count": len(boxes),
        "has_background": find_background_shape(slide) is not None
        or find_background_fill_image(slide) is not None,
    }


def describe_template(template_path):
    prs = Presentation(template_path)
    try:
        auto_title = auto_detect_title_slide_index(prs)
    except TemplateShapeError:
        auto_title = None
    try:
        auto_ref = auto_detect_reference_slide_index(prs)
    except TemplateShapeError:
        auto_ref = None
    return {
        "slide_count": len(prs.slides),
        "auto_title_index": auto_title,
        "auto_reference_index": auto_ref,
        "slides": [describe_slide(s) for s in prs.slides],
    }


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------

def generate_pptx(template_path, sections, date_title, out_path, options=None):
    options = options or GenerationOptions()

    template_prs = Presentation(template_path)
    out_prs = Presentation(template_path)
    strip_all_slides(out_prs)
    blank_layout = find_blank_layout(out_prs)

    title_src = find_title_slide(template_prs, options.title_slide_index)
    ref_slide = find_content_reference_slide(template_prs, options.reference_slide_index)

    bg = resolve_background(
        title_src, ref_slide, options.background_image_path, options.skip_background
    )
    if bg is None and not options.skip_background and not options.background_image_path:
        raise TemplateShapeError(
            "no background picture found on the template's title/reference slides"
        )

    title_textbox_template = find_text_boxes(title_src)[0]

    slide = new_blank_slide(out_prs, blank_layout)
    if bg is not None:
        add_shared_background(slide, bg.blob, bg.left, bg.top, bg.width, bg.height)
    title_shape = clone_shape(slide, title_textbox_template)
    set_single_run_text(title_shape, date_title)
    apply_font_style(title_shape, options.title_font)

    decoration_templates = find_decoration_shapes(ref_slide)
    title_tb_template, body_tb_template = find_text_boxes(ref_slide)[:2]

    for section in sections:
        slide = new_blank_slide(out_prs, blank_layout)
        if bg is not None:
            add_shared_background(slide, bg.blob, bg.left, bg.top, bg.width, bg.height)
        for deco in decoration_templates:
            clone_shape(slide, deco)

        title_shape = clone_shape(slide, title_tb_template)
        set_single_run_text(title_shape, section.title or "(untitled)")
        apply_font_style(title_shape, options.title_font)

        body_shape = clone_shape(slide, body_tb_template)
        fix_autofit(body_shape)
        lines = split_body_paragraphs(section.body)
        set_multiparagraph_body(body_shape, lines)
        apply_font_style(body_shape, options.body_font)
        if not (options.body_font and options.body_font.size_pt):
            shrink_to_fit(body_shape, lines)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    out_prs.save(out_path)
    return out_path


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def default_out_path(date_title):
    slug = re.sub(r"[^A-Za-z0-9]+", "_", date_title).strip("_")
    return os.path.join("output", f"{slug}.pptx")


def _prompt_path(label, extension, hint_path):
    while True:
        try:
            raw = input(f"Path to {label} (.{extension}) [{hint_path}]: ").strip()
        except EOFError:
            raw = ""
        path = os.path.expanduser(raw or hint_path)
        if not os.path.isfile(path):
            print(f"File not found: {path!r}. Try again.")
            continue
        if not path.lower().endswith(f".{extension}"):
            print(f"Expected a .{extension} file, got {path!r}. Try again.")
            continue
        return path


def _prompt_background_fallback():
    print("No background image was found on the template's title/reference slides.")
    try:
        raw = input(
            "Path to a background image to use, or press Enter to proceed without one: "
        ).strip()
    except EOFError:
        raw = ""
    if not raw:
        return None, True
    path = os.path.expanduser(raw)
    if os.path.isfile(path):
        return path, False
    print(f"File not found: {path!r}. Proceeding without a background image.")
    return None, True


def _parse_hex_color(value):
    value = value.strip().lstrip("#")
    if len(value) != 6:
        raise argparse.ArgumentTypeError(f"expected a 6-digit hex color, got {value!r}")
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a 6-digit hex color, got {value!r}")


def _font_style_from_args(family, size, color_hex):
    if family is None and size is None and color_hex is None:
        return None
    return FontStyle(
        family=family,
        size_pt=size,
        color_rgb=_parse_hex_color(color_hex) if color_hex else None,
    )


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", default=None, help="path to the weekly bulletin PDF (prompted for if omitted)")
    parser.add_argument("--template", default=None, help="path to the style-reference PPTX (prompted for if omitted)")
    parser.add_argument("--out", default=None, help="output PPTX path (default: output/<date>.pptx)")
    parser.add_argument(
        "--sections-json", default=None,
        help="skip extraction+review and generate directly from a previously confirmed review_state.json"
    )
    parser.add_argument(
        "--title-slide", type=int, default=None,
        help="1-indexed slide number to use as the title slide (default: auto-detect)"
    )
    parser.add_argument(
        "--reference-slide", type=int, default=None,
        help="1-indexed slide number to use as the content style reference (default: auto-detect)"
    )
    parser.add_argument(
        "--background-image", default=None,
        help="image file to use as the background if none is found on the template"
    )
    parser.add_argument(
        "--no-background", action="store_true",
        help="proceed without a background image instead of being prompted"
    )
    parser.add_argument("--title-font", default=None, help="font family for title text (default: template's own)")
    parser.add_argument("--title-font-size", type=float, default=None, help="font size in points for title text")
    parser.add_argument("--title-font-color", default=None, help="hex RRGGBB color for title text")
    parser.add_argument("--body-font", default=None, help="font family for body text (default: template's own)")
    parser.add_argument("--body-font-size", type=float, default=None, help="font size in points for body text")
    parser.add_argument("--body-font-color", default=None, help="hex RRGGBB color for body text")
    parser.add_argument(
        "--describe-template", action="store_true",
        help="print auto-detected slide indices and previews for --template, then exit"
    )
    return parser.parse_args()


def _print_template_description(template_path):
    info = describe_template(template_path)
    print(f"{template_path}: {info['slide_count']} slide(s)")
    auto_title = info["auto_title_index"]
    auto_ref = info["auto_reference_index"]
    print(f"  auto-detected title slide:     {auto_title + 1 if auto_title is not None else 'none found'}")
    print(f"  auto-detected reference slide: {auto_ref + 1 if auto_ref is not None else 'none found'}")
    for i, s in enumerate(info["slides"]):
        marker = []
        if i == auto_title:
            marker.append("title")
        if i == auto_ref:
            marker.append("reference")
        tag = f" [{', '.join(marker)}]" if marker else ""
        title_preview = (s["title_text"] or "").splitlines()[0][:60] if s["title_text"] else ""
        print(
            f"  slide {i + 1:>3}{tag}: {s['text_box_count']} text box(es), "
            f"background={'yes' if s['has_background'] else 'no'}"
            + (f", title~{title_preview!r}" if title_preview else "")
        )


def main():
    args = parse_args()

    template_path = args.template or _prompt_path("PowerPoint template", "pptx", DEFAULT_TEMPLATE)

    if args.describe_template:
        _print_template_description(template_path)
        return

    if args.sections_json:
        date_title, sections = ex.load_sections_json(args.sections_json)
        sections = [s for s in sections if s.include]
    else:
        pdf_path = args.pdf or _prompt_path("bulletin PDF", "pdf", DEFAULT_PDF)
        date_title, raw_sections = ex.extract_sections(pdf_path)
        date_title, sections = ex.run_review(raw_sections, date_title)
        if sections is None:
            print("Quit without generating.")
            return

    options = GenerationOptions(
        title_slide_index=(args.title_slide - 1) if args.title_slide else None,
        reference_slide_index=(args.reference_slide - 1) if args.reference_slide else None,
        background_image_path=args.background_image,
        skip_background=args.no_background,
        title_font=_font_style_from_args(args.title_font, args.title_font_size, args.title_font_color),
        body_font=_font_style_from_args(args.body_font, args.body_font_size, args.body_font_color),
    )

    if not options.background_image_path and not options.skip_background:
        template_prs = Presentation(template_path)
        title_src = find_title_slide(template_prs, options.title_slide_index)
        ref_slide = find_content_reference_slide(template_prs, options.reference_slide_index)
        if resolve_background(title_src, ref_slide) is None:
            path, skip = _prompt_background_fallback()
            options.background_image_path = path
            options.skip_background = skip

    out_path = args.out or default_out_path(date_title)
    result = generate_pptx(template_path, sections, date_title, out_path, options=options)
    print(f"\nGenerated {result} ({len(sections)} content slide(s) + 1 title slide).")


if __name__ == "__main__":
    main()

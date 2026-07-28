# SlideSmith

**PDF to PowerPoint, without the copy-pasting.**

SlideSmith reads a structured PDF, breaks it into sections, and drops that content into a PowerPoint deck styled after a reference template you provide -- same fonts, same layout, same background, every time. It started as a tool for turning a weekly church bulletin into announcement slides, but the underlying idea is general: any PDF with a repeating section structure (a bulletin, a program, a report, a syllabus) can be extracted and pushed through a template the same way.

Work on multiple documents at once -- each open tab is a fully independent PDF + template + edit session, so you can extract one deck while generating another.

## Features

- **Extraction** -- pulls titled sections out of a source PDF automatically.
- **Review workspace** -- include/exclude, add, delete, merge, and reorder sections; edit title and body text directly.
- **Template-driven styling** -- auto-detects a title slide, a content-reference slide, and a background image from any `.pptx` template; override any of it (slide picks, background, per-role font family/size/color).
- **Live preview** -- see the composed slide text before generating.
- **Multi-document tabs** -- open several PDFs/templates at once, each with its own independent extract/generate progress running in the background.
- **Template presets & recent files** -- save frequently-used templates for one-click reuse; recently-opened PDFs are one click away from the File menu.
- **Standard desktop affordances** -- menu bar, keyboard shortcuts (`Ctrl+T` new tab, `Ctrl+O` open PDF, `Ctrl+G` generate, ...), and drag-and-drop of `.pdf`/`.pptx` files onto the window.

## Run

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Start the GUI:

```bash
python gui_app.py
```

## Workflow

Each tab moves through four stages, but nothing is locked to a straight line -- jump to any stage at any time via the sidebar:

1. **Import** -- pick a source PDF and a PowerPoint template. Save/reuse template presets.
2. **Review** -- edit extracted sections: toggle inclusion, add/delete, merge, reorder, edit text.
3. **Preview** -- see an in-app approximation of the final slide content for everything currently included.
4. **Export** -- choose an output path and generate the `.pptx`.

## Command-line usage

The extraction and generation logic also runs headless, without the GUI, via `run_automate.py`:

```bash
python run_automate.py --pdf bulletin.pdf --template style_reference.pptx --out output/deck.pptx
```

Run `python run_automate.py --help` for the full set of options (manual slide/font overrides, background image control, `--describe-template` for inspecting a template's auto-detected slides, and more).

## Notes

- Extraction and generation run in background worker threads (one pair per open tab), so the UI stays responsive and multiple documents can process concurrently.
- `gui/` contains the PySide6 desktop app; `extract_and_review.py` and `run_automate.py` contain the reusable extraction/generation logic shared by both the GUI and the CLI.

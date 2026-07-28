"""Recently-opened bulletin PDF persistence, mirroring TemplatePresetStore's
file-backed JSON pattern but scoped to PDFs opened via File > Open / drag-and-drop.
"""
import json
import os


class RecentFilesStore:
    def __init__(self, app_name="SlideSmith", max_entries=10):
        data_home = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
        self.dir_path = os.path.join(data_home, app_name.lower())
        self.path = os.path.join(self.dir_path, "recent_pdfs.json")
        self.max_entries = max_entries

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return []
        recent = data.get("recent", [])
        return [p for p in recent if isinstance(p, str) and p.strip() and os.path.isfile(p)]

    def save(self, paths):
        os.makedirs(self.dir_path, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"recent": paths}, handle, indent=2)

    def add(self, path):
        clean = os.path.abspath(path)
        recent = [p for p in self.load() if p != clean]
        recent.insert(0, clean)
        recent = recent[: self.max_entries]
        self.save(recent)
        return recent

"""Template preset persistence for the GUI import workflow."""
import json
import os


class TemplatePresetStore:
    def __init__(self, app_name="SlideSmith"):
        data_home = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
        self.dir_path = os.path.join(data_home, app_name.lower())
        self.path = os.path.join(self.dir_path, "template_presets.json")

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return []
        presets = data.get("presets", [])
        return [p for p in presets if isinstance(p, str) and p.strip()]

    def save(self, presets):
        os.makedirs(self.dir_path, exist_ok=True)
        payload = {"presets": presets}
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)

    def add(self, path):
        clean = os.path.abspath(path)
        presets = self.load()
        presets = [p for p in presets if p != clean]
        presets.insert(0, clean)
        self.save(presets[:20])
        return presets[:20]

    def remove(self, path):
        clean = os.path.abspath(path)
        presets = [p for p in self.load() if p != clean]
        self.save(presets)
        return presets

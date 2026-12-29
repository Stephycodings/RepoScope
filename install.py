"""Install the RepoScope skill and startup reminder into a Claude Code config."""
import json
import os
from pathlib import Path
import shutil
import tempfile

SOURCE = Path(__file__).resolve().parent / ".claude"
FILES = ("SKILL.md", "scope.py", "discovery.md")


def install(config):
    source = SOURCE / "skills/reposcope"
    target = config / "skills/reposcope"
    settings = config / "settings.json"
    if settings.is_symlink() or target.is_symlink():
        raise ValueError("Refusing to replace a symlink")
    original = settings.read_bytes() if settings.exists() else None
    data = json.loads(original) if original is not None else {}
    if data.get("disableAllHooks"):
        raise ValueError("Hooks are disabled in this configuration")
    startup = data.setdefault("hooks", {}).setdefault("SessionStart", [])
    reminder = json.loads((SOURCE / "settings.json").read_text())["hooks"]["SessionStart"][0]
    if reminder not in startup:
        startup.append(reminder)
    if target.exists():
        if any((target / f).read_bytes() != (source / f).read_bytes() for f in FILES):
            raise ValueError(f"Existing skill differs at {target}. Leaving it untouched.")
    else:
        target.mkdir(parents=True)
        for f in FILES:
            shutil.copyfile(source / f, target / f)
    if original is not None and json.loads(original) == data:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=config, delete=False) as tmp:
        json.dump(data, tmp, indent=2, ensure_ascii=False)
        tmp.write("\n")
    if (settings.read_bytes() if settings.exists() else None) != original:
        Path(tmp.name).unlink()
        raise ValueError("Settings changed during installation. Retry.")
    os.replace(tmp.name, settings)


if __name__ == "__main__":
    install(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"))

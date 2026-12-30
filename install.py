"""Install the RepoScope skill and startup reminder into a Claude Code config."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile

SOURCE = Path(__file__).resolve().parent / ".claude"
FILES = ("SKILL.md", "scope.py", "approval.py")
PREVIOUS_APPROVAL = "d1eac163c7662670bc230a639a03c32094b01452bc7267f2afc4c6aebcfb56b1"
PREVIOUS_SKILL = "d85d8f508c9487e805aa57346524e79cce0035ef9f18736aa082cd6c69689f92"
# Exact shipped files from the first release. Preserve local customizations.
LEGACY = {
    "SKILL.md": "340f2e4d3f87e2c22c4b5d77d589d968c23ba64a6f62177ea7370cd469122a9d",
    "discovery.md": "d522a607d27fca40fc8ccc08bf24f0c3c35154922240b6d3b49f3fb335bb462f",
}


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
    approvals = data["hooks"].setdefault("UserPromptSubmit", [])
    command = shlex.join(["python3", "-I", str(target.resolve() / "approval.py")])
    approval = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
    if approval not in approvals:
        approvals.append(approval)
    stops = data["hooks"].setdefault("Stop", [])
    if approval not in stops:
        stops.append(approval)
    if target.exists():
        for name in FILES:
            path = target / name
            if name == "approval.py" and not path.exists() and not path.is_symlink():
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Unexpected file at {path}")
            current = path.read_bytes()
            known = {LEGACY.get(name)}
            if name == "scope.py":
                known.add("b422fe312e8d0f07d92564a99cea7c8a962c7e4984974e1834eba4532a2b1856")
            if name == "SKILL.md":
                known.add("da67d129d24f5321c02c27bd3a7a8abb90804f043de953dd869238091c69c339")
                known.add("150d7dbd075ae2811ec2c5d43c067e6f854bc698bd5339becb524d69bc4bc478")
                known.add("029249ba8e9e62c808b1cd609fe282bbb2e441d0d8d16099e3ca2f3cd04568f7")
                known.add("c0ab4b08535ec54e026e364721bc3440a8616c3c962464995fd3240e446dc40e")
                known.update((PREVIOUS_SKILL, "66e3946797c89de1f53369fbef6d1f02992e0837fab180e304dd3ff5e6c904a8"))
            if name == "approval.py":
                known.add("2ed8835c5e02761684b017bb20981a85c8689a0f325aef48c36354830164ea91")
                known.add("e7abbfd0c45a93c7b2981745be3eef468c6024ca7140b84086b2b90ddd0c7db0")
                known.add("dc0978b5913cca7fa41d0ab7b9274ea9bf62818df85988b3ea9156c56bccef71")
                known.add("611cd329649b741cca6603cab04e10009fe7670b6a766f37e415257dbdc937f6")
                known.update((PREVIOUS_APPROVAL, "42b6da0557593f80ff2d95dbdd95bf9b1edb2f3054a67b3eac8953c77d0181ba"))
            if current != (source / name).read_bytes() and hashlib.sha256(current).hexdigest() not in known:
                raise ValueError(f"Existing skill differs at {target}. Leaving it untouched.")
        for name in ("scope.py", "approval.py", "SKILL.md"):
            path = target / name
            updated = (source / name).read_bytes()
            if not path.exists() or path.read_bytes() != updated:
                with tempfile.NamedTemporaryFile(dir=target, delete=False) as tmp:
                    tmp.write(updated)
                os.replace(tmp.name, path)
        guide = target / "discovery.md"
        if not guide.is_symlink() and guide.is_file() and hashlib.sha256(guide.read_bytes()).hexdigest() == LEGACY["discovery.md"]:
            guide.unlink()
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

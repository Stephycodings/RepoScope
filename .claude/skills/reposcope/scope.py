"""Maintain an explicit, reversible pause list in Claude Code project settings."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile


def read(path):
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path}")
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def write(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def validate(names):
    for name in names:
        if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name)
                or name.lower() == "reposcope"):
            raise ValueError(f"Unsupported skill name: {name!r}")


def scope(root, requested=None, *, keep=(), forget=()):
    directory = root / ".claude"
    if directory.is_symlink():
        raise ValueError("Refusing symlinked .claude directory")
    settings = directory / "settings.local.json"
    state = directory / "reposcope.local.json"
    config = read(settings)
    overrides = config.get("skillOverrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("Invalid skillOverrides")
    saved = read(state)
    if state.exists() and (set(saved) - {"paused", "alwaysKeep"} or not isinstance(saved.get("paused"), list)
                           or not isinstance(saved.get("alwaysKeep", []), list)):
        raise ValueError("Unrecognized RepoScope state")
    previous = saved.get("paused", [])
    validate(previous)
    paused = set(previous)
    validate(saved.get("alwaysKeep", []))
    pinned = set(saved.get("alwaysKeep", []))
    conflicts = {n for n in paused if overrides.get(n) != "off"}
    if requested is None:
        return {"paused": sorted(paused), "alwaysKeep": sorted(pinned), "conflicts": sorted(conflicts),
                "otherLocalOverrides": {k: v for k, v in overrides.items() if k not in paused}}
    validate(requested)
    wanted = set(requested)
    validate(keep)
    validate(forget)
    preferences = (pinned | set(keep)) - set(forget)
    protected = {n.lower() for n in preferences}
    if any(n.lower() in protected for n in wanted):
        raise ValueError("A skill is always kept in this project. Use reposcope:forget NAME first.")
    conflicts.update((wanted - paused).intersection(overrides))
    if conflicts:
        raise ValueError(f"Local overrides conflict for {sorted(conflicts)}. No changes made.")
    if wanted == paused and preferences == pinned:
        return scope(root)
    for name in paused - wanted:
        del overrides[name]
    overrides.update(dict.fromkeys(sorted(wanted), "off"))
    if overrides:
        config["skillOverrides"] = overrides
    else:
        config.pop("skillOverrides", None)
    directory.mkdir(exist_ok=True)
    record = {"paused": sorted(wanted)}
    if preferences:
        record["alwaysKeep"] = sorted(preferences)
    if wanted or preferences:
        write(state, record)
    try:
        if wanted != paused:
            write(settings, config)
    except OSError:
        if wanted or preferences:
            if saved:
                write(state, saved)
            else:
                state.unlink()
        raise
    if not wanted and not preferences:
        state.unlink()
    return scope(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    commands.add_parser("status").set_defaults(names=None)
    commands.add_parser("apply").add_argument("names", nargs="*")
    args = parser.parse_args()
    try:
        print(json.dumps(scope(Path.cwd(), args.names), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"RepoScope: {exc}\n")

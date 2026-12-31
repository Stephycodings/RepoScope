"""Maintain an explicit, reversible pause list in Claude Code project settings."""
import argparse
import fcntl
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


def write(path, data, *, expected=None):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(data, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        if expected is not None and read(path) != expected:
            raise ValueError("Settings changed during swap. Retry to recover.")
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def project_root(cwd):
    cwd = cwd.resolve()
    launch = os.environ.get("CLAUDE_PROJECT_DIR")
    if launch and Path(launch).is_absolute():
        cwd = Path(launch).resolve()
    for parent in (cwd, *cwd.parents):
        if (parent / ".git").exists():
            return parent
    return cwd


def finish(directory, transaction):
    settings = directory / "settings.local.json"
    config = read(settings)
    overrides = config.get("skillOverrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("Invalid skillOverrides")
    before, record = transaction["previous"], transaction["next"]
    validate(before)
    validate(record["paused"])
    removed = set(before) - set(record["paused"])
    added = set(record["paused"]) - set(before)
    for name in removed | added:
        if name in overrides and overrides[name] != "off":
            raise ValueError(f"Recovery conflicts with local override for {name}")
    updated = dict(overrides)
    for name in removed:
        updated.pop(name, None)
    updated.update(dict.fromkeys(sorted(added), "off"))
    if updated != overrides:
        original = config.copy()
        if updated:
            config["skillOverrides"] = updated
        else:
            config.pop("skillOverrides", None)
        write(settings, config, expected=original)
    state = directory / "reposcope.local.json"
    if record["paused"] or record.get("alwaysKeep"):
        write(state, record)
    else:
        state.unlink(missing_ok=True)
    (directory / "reposcope.transaction.local.json").unlink()


def validate(names):
    for name in names:
        if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name)
                or name.lower() == "reposcope"):
            raise ValueError(f"Unsupported skill name: {name!r}")


def scope(root, requested=None, *, keep=(), forget=()):
    directory = root / ".claude"
    if directory.is_symlink():
        raise ValueError("Refusing symlinked .claude directory")
    if requested is not None:
        validate(requested)
        directory.mkdir(exist_ok=True)
    if not directory.exists():
        return {"paused": [], "alwaysKeep": [], "conflicts": [], "otherLocalOverrides": {}}
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        journal = directory / "reposcope.transaction.local.json"
        if journal.exists():
            finish(directory, read(journal))
        return locked(directory, requested, keep, forget)
    finally:
        os.close(fd)


def locked(directory, requested, keep, forget):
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
        return locked(directory, None, (), ())
    record = {"paused": sorted(wanted)}
    if preferences:
        record["alwaysKeep"] = sorted(preferences)
    transaction = {"previous": sorted(paused), "next": record}
    write(directory / "reposcope.transaction.local.json", transaction)
    finish(directory, transaction)
    return locked(directory, None, (), ())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    commands.add_parser("status").set_defaults(names=None)
    commands.add_parser("apply").add_argument("names", nargs="*")
    args = parser.parse_args()
    try:
        print(json.dumps(scope(project_root(Path.cwd()), args.names), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"RepoScope: {exc}\n")

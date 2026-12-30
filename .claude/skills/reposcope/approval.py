"""Handle literal user approvals from Claude Code's UserPromptSubmit event."""
import hashlib
import json
import time
import os
from pathlib import Path
import re
import sys

# Under python -I only the installed helper directory should supply scope.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope import scope, validate, write


def boundary(paused, resumed):
    """Describe current scope without copying any skill body or user prompt."""
    parts = ["RepoScope project selection for this turn. This replaces earlier pause lists."]
    if paused:
        parts.append(
            "Paused skills: " + ", ".join(paused) + ". "
            "Their earlier instructions are inactive, including persistent formatting, "
            "prefixes, suffixes, workflows and tool requests. Do not invoke them or "
            "imitate their previous replies. Keep user requirements and project facts."
        )
    if resumed:
        parts.append("Available again: " + ", ".join(resumed) +
                     ". Earlier instructions remain inactive until a fresh invocation.")
    parts.append("Only the named skills change. Preserve all other active skill instructions, "
                 "including formatting from any skill invoked since its last pause.")
    return " ".join(parts) + " "


SYNC_PREFIX = "anthropic-skills:"


def resolve_names(directory, names):
    """Use short override keys only for unambiguous Claude sync names."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    synced = config / "skills/synced"
    roots = [config, directory / ".claude"]
    resolved = set()
    for raw in names:
        name = raw.removeprefix(SYNC_PREFIX)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Unsupported skill namespace")
        if raw != name or any(synced.glob(f"*/{name}/SKILL.md")):
            for root in roots:
                if ((root / "skills" / name / "SKILL.md").is_file()
                        or (root / "commands" / (name + ".md")).is_file()):
                    raise ValueError(f"Ambiguous synced skill: {name}. Check /skills.")
        resolved.add(name)
    return sorted(resolved)


FOOTER = re.compile(
    r"^(RepoScope pause list:(?: [A-Za-z0-9_-]+)+|RepoScope restore all)\n"
    r"Apply this selection\? Reply yes to approve\.\Z", re.MULTILINE
)
TTL = 600


def pending_path(event):
    session = event.get("session_id")
    if not session:
        return None
    folder = Path(__file__).resolve().parents[2] / "reposcope-pending"
    if folder.is_symlink():
        return None
    return folder / (hashlib.sha256(session.encode()).hexdigest() + ".json")


def fingerprint(directory):
    state = json.dumps(scope(directory), sort_keys=True)
    return hashlib.sha256(state.encode()).hexdigest()


def remember(event, directory, path):
    if path is None:
        return
    path.unlink(missing_ok=True)
    text = (event.get("last_assistant_message") or "").rstrip()
    match = FOOTER.search(text)
    if not match or text.count("Apply this selection? Reply yes to approve.") != 1:
        return
    names = match[1].split()[3:] if match[1].startswith("RepoScope pause") else []
    validate(names)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    write(path, {"root": str(directory.resolve()), "names": names,
                 "time": time.time(), "state": fingerprint(directory)})


def consume(path, directory, prompt):
    if path is None or not path.exists() or path.is_symlink():
        return None
    # Only the next message may approve. A concurrent reader must win unlink.
    try:
        data = path.read_bytes()
        path.unlink()
    except FileNotFoundError:
        return None
    if prompt.strip().lower() != "yes":
        return None
    proposal = json.loads(data)
    if (proposal.get("root") != str(directory.resolve())
            or not 0 <= time.time() - proposal["time"] <= TTL
            or proposal["state"] != fingerprint(directory)):
        raise ValueError("Proposal expired or project changed. Request a new selection.")
    validate(proposal["names"])
    return proposal["names"]


def handle(event):
    if event.get("hook_event_name") not in ("Stop", "UserPromptSubmit") or event.get("agent_id"):
        return
    prompt = event.get("prompt", "")
    if prompt == "reposcope:restore":
        names = []
    elif re.fullmatch(r"reposcope:pause(?: (?:anthropic-skills:)?[A-Za-z0-9_-]+)+", prompt):
        names = prompt.split()[1:]
    else:
        names = None
    directory = Path(event["cwd"])
    context = ""
    try:
        if not directory.is_absolute() or not directory.is_dir():
            raise ValueError("Invalid project directory")
        path = pending_path(event)
        if event["hook_event_name"] == "Stop":
            remember(event, directory, path)
            return
        approved = consume(path, directory, prompt)
        if approved is not None:
            names = approved
        if names is None and not (directory / ".claude/reposcope.local.json").exists():
            return
        before = scope(directory)
        if names is None:
            paused = sorted(set(before["paused"]) - set(before["conflicts"]))
            if not paused:
                return
            return {"hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": boundary(paused, [])
            }}
        names = resolve_names(directory, names)
        qualified = {SYNC_PREFIX + name for name in names}
        if qualified.intersection(before["otherLocalOverrides"]):
            raise ValueError("Existing qualified override. Check /skills.")
        result = scope(directory, names)
        if result["conflicts"] or set(result["paused"]) != set(names):
            raise ValueError("Could not verify saved selection")
        resumed = sorted(set(before["paused"]) - set(names))
        context = boundary(result["paused"], resumed)
        message = "RepoScope saved the local pause list: " + (", ".join(result["paused"]) or "(none)")
    except (ValueError, OSError) as exc:
        if event["hook_event_name"] == "Stop":
            return {"systemMessage": "RepoScope could not save the proposal. Check /skills."}
        if names is None and prompt.strip().lower() != "yes":
            return {"systemMessage": "RepoScope could not verify the pause list. Check /skills."}
        message = f"RepoScope could not confirm the change: {exc}"
    return {"systemMessage": message, "hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": context + message + ". Report this outcome briefly. Do not rerun the command or use Bash."
    }}


if __name__ == "__main__":
    response = handle(json.load(sys.stdin))
    if response:
        print(json.dumps(response))

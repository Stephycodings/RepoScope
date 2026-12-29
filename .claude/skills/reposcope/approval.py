"""Handle literal user approvals from Claude Code's UserPromptSubmit event."""
import json
import os
from pathlib import Path
import re
import sys

# Under python -I only the installed helper directory should supply scope.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope import scope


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


def handle(event):
    if event.get("hook_event_name") != "UserPromptSubmit" or event.get("agent_id"):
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
        if names is None:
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

"""Handle literal user approvals from Claude Code's UserPromptSubmit event."""
import json
from pathlib import Path
import re
import sys

# Under python -I only the installed helper directory should supply scope.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope import scope


def handle(event):
    if event.get("hook_event_name") != "UserPromptSubmit" or event.get("agent_id"):
        return
    prompt = event.get("prompt", "")
    if prompt == "reposcope:restore":
        names = []
    elif re.fullmatch(r"reposcope:pause(?: [A-Za-z0-9_-]+)+", prompt):
        names = prompt.split()[1:]
    else:
        return
    directory = Path(event["cwd"])
    try:
        if not directory.is_absolute() or not directory.is_dir():
            raise ValueError("Invalid project directory")
        result = scope(directory, names)
        if result["conflicts"] or set(result["paused"]) != set(names):
            raise ValueError("Could not verify saved selection")
        message = "RepoScope saved the local pause list: " + (", ".join(result["paused"]) or "(none)")
    except (ValueError, OSError) as exc:
        message = f"RepoScope could not confirm the change: {exc}"
    return {"systemMessage": message, "hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": message + ". Report this outcome briefly. Do not rerun the command or use Bash."
    }}


if __name__ == "__main__":
    response = handle(json.load(sys.stdin))
    if response:
        print(json.dumps(response))

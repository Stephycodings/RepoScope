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


def boundary(paused, resumed, pinned):
    """Describe current scope without copying any skill body or user prompt."""
    parts = ["RepoScope project selection for this turn. This replaces earlier pause lists."]
    if pinned:
        parts.append("Always keep available in this project: " + ", ".join(pinned) +
                     ". Exclude these from every proposed pause list. Availability does not require invocation.")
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


ALIASES = {"excel": "xlsx", "powerpoint": "pptx", "word": "docx"}
ACTION = re.compile(r"yes,? (?:but )?(?=(?:always keep|keep|pause) )")


def installed_names(directory):
    """Only folder names are needed. Never read or execute candidate instructions."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    roots = (config / "skills", directory / ".claude/skills")
    local = {p.parent.name for root in roots for p in root.glob("*/SKILL.md") if p.is_file()}
    synced = {p.parent.name for p in (config / "skills/synced").glob("*/*/SKILL.md")
              if p.is_file() and not p.parent.parent.name.startswith(".")}
    return local, synced


def match_list(text, candidates, synced=None):
    result = set()
    for phrase in re.split(r" *, *(?:and )?| and ", text):
        item = re.fullmatch(r"(?:the )?(`?)((?:anthropic-skills:)?[a-z0-9_-]+)\1(?: skills?)?", phrase)
        if not item:
            raise ValueError("Please clarify which skills to keep and pause.")
        token = item[2]
        keys = {token.removeprefix(SYNC_PREFIX)}
        if token in ALIASES:
            keys.add(ALIASES[token])
        pool = synced if synced is not None and token.startswith(SYNC_PREFIX) else candidates
        matches = {name for name in pool if name.lower() in keys}
        if len(matches) != 1:
            raise ValueError("Each name must identify one skill. Check the proposal and /skills.")
        result.update(matches)
    return result


def adjust(reply, proposed, directory):
    """Validate both clauses before the caller writes a single selection."""
    if reply == "yes":
        return proposed, [], []
    body = ACTION.sub("", reply, count=1).removesuffix(".").removesuffix("!")
    clauses = re.split(r"(?:, (?:and )?| and )(?=(?:always keep|keep|pause) )", body)
    actions = {}
    for clause in clauses:
        if clause.startswith("always keep "):
            verb, text = "always", clause[len("always keep "):].removesuffix(" for this project")
        else:
            verb, _, text = clause.partition(" ")
        if verb not in ("keep", "pause", "always") or verb in actions:
            raise ValueError("Use one keep list and one pause list.")
        if verb == "always":
            local, synced = installed_names(directory)
            text = re.sub(r" (?:active|enabled|on)$", "", text)
            actions[verb] = match_list(text, set(proposed) | local | synced, synced)
        elif verb == "keep":
            text = re.sub(r" (?:active|enabled|on)$", "", text)
            actions[verb] = match_list(text, proposed)
        else:
            local, synced = installed_names(directory)
            actions[verb] = match_list(text.removesuffix(" too"), local | synced, synced)
    permanent = actions.get("always", set())
    kept = actions.get("keep", set()) | permanent
    added = actions.get("pause", set())
    validate(added)
    if {n.lower() for n in kept} & {n.lower() for n in added}:
        raise ValueError("The same skill cannot be kept and paused.")
    return sorted((set(proposed) - kept) | added), sorted(kept), sorted(permanent)


def consume(path, directory, prompt):
    if path is None or not path.exists() or path.is_symlink():
        return None
    # Only the next message may approve. A concurrent reader must win unlink.
    try:
        data = path.read_bytes()
        path.unlink()
    except FileNotFoundError:
        return None
    reply = re.sub(r"[ \t]+", " ", prompt.strip().lower())
    if reply != "yes" and not ACTION.match(reply):
        return None
    proposal = json.loads(data)
    if (proposal.get("root") != str(directory.resolve())
            or not 0 <= time.time() - proposal["time"] <= TTL
            or proposal["state"] != fingerprint(directory)):
        raise ValueError("Proposal expired or project changed. Request a new selection.")
    validate(proposal["names"])
    return adjust(reply, proposal["names"], directory)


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
        kept, permanent = [], []
        approved = consume(path, directory, prompt)
        if approved is not None:
            names, kept, permanent = approved
        forget = re.fullmatch(r"reposcope:forget ([A-Za-z0-9_-]+)", prompt)
        if forget:
            before = scope(directory)
            remove = match_list(forget[1].lower(), before["alwaysKeep"])
            result = scope(directory, before["paused"], forget=remove)
            message = "RepoScope removed the always-keep preference for " + ", ".join(remove)
            return {"systemMessage": message, "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": boundary(result["paused"], [], result["alwaysKeep"]) +
                message + ". Availability is unchanged. Confirm briefly."
            }}
        if names is None and not (directory / ".claude/reposcope.local.json").exists():
            return
        before = scope(directory)
        if names is None:
            paused = sorted(set(before["paused"]) - set(before["conflicts"]))
            if not paused and not before["alwaysKeep"]:
                return
            return {"hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": boundary(paused, [], before["alwaysKeep"])
            }}
        resolve_names(directory, kept)
        restricted = set(before["otherLocalOverrides"])
        if any(key in restricted or SYNC_PREFIX + key in restricted for key in kept):
            raise ValueError("An existing override controls a requested skill. Check /skills.")
        names = resolve_names(directory, names)
        qualified = {SYNC_PREFIX + name for name in names}
        if qualified.intersection(before["otherLocalOverrides"]):
            raise ValueError("Existing qualified override. Check /skills.")
        result = scope(directory, names, keep=permanent)
        if result["conflicts"] or set(result["paused"]) != set(names):
            raise ValueError("Could not verify saved selection")
        resumed = sorted(set(before["paused"]) - set(names))
        context = boundary(result["paused"], resumed, result["alwaysKeep"])
        message = "RepoScope saved the local pause list: " + (", ".join(result["paused"]) or "(none)")
        if result["alwaysKeep"]:
            message += ". Always keep in this project: " + ", ".join(result["alwaysKeep"])
        if kept:
            message += ". Excluded from pausing: " + ", ".join(kept)
    except (ValueError, OSError) as exc:
        if event["hook_event_name"] == "Stop":
            return {"systemMessage": "RepoScope could not save the proposal. Check /skills."}
        if names is None and not prompt.strip().lower().startswith(("yes", "reposcope:forget")):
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

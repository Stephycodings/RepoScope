import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parent / ".claude/skills/reposcope/scope.py"


class ScopeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = self.root / ".claude/settings.local.json"

    def call(self, *args, fails=False):
        result = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, int(fails), result.stderr)
        if not fails:
            return json.loads(result.stdout)

    def test_preview_swap_restore(self):
        self.assertEqual(self.call("status")["paused"], [])
        self.assertFalse(self.settings.parent.exists())
        skills = [f"s{i}" for i in range(10)]
        for paused in (skills[3:], skills[:7]):
            self.call("apply", *paused)
            self.assertEqual(json.loads(self.settings.read_text()),
                             {"skillOverrides": dict.fromkeys(paused, "off")})
        self.call("apply")
        self.assertEqual(json.loads(self.settings.read_text()), {})

    def test_interrupted_swap_and_restore(self):
        self.call("apply", "pdf")
        # Exit after replacing settings, before finalizing the ownership record.
        interrupt = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import scope
replace = os.replace
def cut(src, dst):
    replace(src, dst)
    if Path(dst).name == "settings.local.json":
        os._exit(29)
os.replace = cut
scope.scope(Path.cwd(), sys.argv[2:])
"""
        for requested in (["excel"], []):
            proc = subprocess.run([sys.executable, "-c", interrupt, str(SCRIPT.parent),
                                   *requested], cwd=self.root)
            self.assertEqual(proc.returncode, 29)
            config = json.loads(self.settings.read_text())
            config["env"] = {"KEEP": "yes"}
            self.settings.write_text(json.dumps(config))
            self.assertEqual(self.call("status")["paused"], requested)
            self.assertFalse((self.settings.parent / "reposcope.transaction.local.json").exists())
        self.assertEqual(json.loads(self.settings.read_text()), {"env": {"KEEP": "yes"}})

    def test_retry_after_settings_edit_during_replace(self):
        self.call("apply", "pdf")
        simulate = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import scope
original = scope.write
def external_edit(path, data, **kwargs):
    if path.name == "settings.local.json":
        config = scope.read(path)
        config["env"] = {"OTHER": "survives"}
        path.write_text(json.dumps(config))
    return original(path, data, **kwargs)
scope.write = external_edit
scope.scope(Path.cwd(), ["excel"])
"""
        proc = subprocess.run([sys.executable, "-c", simulate, str(SCRIPT.parent)],
                              cwd=self.root, capture_output=True, text=True)
        self.assertIn("Settings changed", proc.stderr)
        self.assertEqual(self.call("status")["paused"], ["excel"])
        self.call("apply")
        self.assertEqual(json.loads(self.settings.read_text()), {"env": {"OTHER": "survives"}})

    def test_retry_partial_install(self):
        from install import install
        config = self.root / "config"
        install(config)
        target = config / "skills/reposcope/scope.py"
        target.unlink()
        install(config)
        self.assertEqual(target.read_bytes(), SCRIPT.read_bytes())

    def test_nested_restore(self):
        (self.root / ".git").mkdir()
        self.call("apply", "pdf")
        child = self.root / "src"
        child.mkdir()
        result = subprocess.run([sys.executable, SCRIPT, "apply"], cwd=child,
                                capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(child)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.settings.read_text()), {})
        self.assertFalse((child / ".claude").exists())

    def test_preserve_user_settings(self):
        self.settings.parent.mkdir()
        original = {"env": {"A": "B"}, "skillOverrides": {"docs": "off"}}
        self.settings.write_text(json.dumps(original))
        self.call("apply", "docs", fails=True)
        self.call("apply", "other")
        self.call("apply")
        self.assertEqual(json.loads(self.settings.read_text()), original)

    def test_external_change(self):
        self.call("apply", "docs")
        changed = '{"skillOverrides":{"docs":"on"}}'
        self.settings.write_text(changed)
        self.call("apply", fails=True)
        self.assertEqual(self.settings.read_text(), changed)

    def test_invalid_input(self):
        for name in ("reposcope", "plugin:skill", "../bad"):
            self.call("apply", name, fails=True)
        self.assertFalse(self.settings.parent.exists())
        self.settings.parent.mkdir()
        self.settings.write_text("{")
        self.call("apply", "docs", fails=True)
        self.assertEqual(self.settings.read_text(), "{")

    def test_startup_install(self):
        from install import install
        config = self.root / ".claude"
        config.mkdir()
        path = config / "settings.json"
        existing = {"matcher": "resume", "hooks": []}
        path.write_text(json.dumps({"hooks": {"SessionStart": [existing]}, "env": {"A":"B"}}))
        install(config)
        install(config)
        result = json.loads(path.read_text())
        self.assertEqual(result["env"], {"A":"B"})
        previous, kickoff = result["hooks"]["SessionStart"]
        self.assertEqual(previous, existing)
        self.assertEqual(kickoff["matcher"], "^startup$")
        output = subprocess.check_output(["/bin/sh", "-c", kickoff["hooks"][0]["command"]], text=True)
        self.assertIn("reposcope", output)
        self.assertTrue((config / "skills/reposcope/SKILL.md").is_file())
        self.assertFalse((config / "skills/reposcope/discovery.md").exists())

    def test_upgrade_and_preserve_customizations(self):
        import hashlib
        from unittest.mock import patch
        import install
        target = self.root / "skills/reposcope"
        install.install(self.root)
        legacy = {"SKILL.md": b"old skill", "discovery.md": b"old guide"}
        for name, body in legacy.items():
            (target / name).write_bytes(body)
        digests = {name: hashlib.sha256(body).hexdigest() for name, body in legacy.items()}
        with patch.dict(install.LEGACY, digests):
            install.install(self.root)
        self.assertEqual((target / "SKILL.md").read_bytes(),
                         (install.SOURCE / "skills/reposcope/SKILL.md").read_bytes())
        self.assertFalse((target / "discovery.md").exists())
        (target / "discovery.md").write_text("custom guide")
        install.install(self.root)
        self.assertEqual((target / "discovery.md").read_text(), "custom guide")
        (target / "SKILL.md").write_text("custom skill")
        with self.assertRaises(ValueError):
            install.install(self.root)
        self.assertEqual((target / "SKILL.md").read_text(), "custom skill")

    def test_exact_approval_hook(self):
        from install import install
        config = self.root / "personal config"
        install(config)
        install(config)
        hooks = json.loads((config / "settings.json").read_text())["hooks"]
        entry, = hooks["UserPromptSubmit"]
        command = entry["hooks"][0]["command"]

        def submit(prompt, **extra):
            event = dict(hook_event_name="UserPromptSubmit", cwd=str(self.root), prompt=prompt)
            event.update(extra)
            return subprocess.check_output(["/bin/sh", "-c", command],
                                           input=json.dumps(event), text=True)

        for invalid in ["yes", "reposcope:pause", "example reposcope:pause docs",
                        "reposcope:restore\nextra", "reposcope:pause docs; echo", "/reposcope"]:
            self.assertEqual(submit(invalid), "")
        self.assertEqual(submit("reposcope:pause docs", agent_id="nested"), "")
        self.assertFalse(self.settings.exists())
        submit("reposcope:pause docs slides")
        self.assertEqual(self.call("status")["paused"], ["docs", "slides"])
        submit("reposcope:pause code")
        self.assertEqual(self.call("status")["paused"], ["code"])
        self.assertIn("could not confirm", submit("reposcope:pause reposcope"))
        self.assertEqual(self.call("status")["paused"], ["code"])
        submit("reposcope:restore")
        self.assertEqual(self.call("status")["paused"], [])

    def test_prompt_context_tracks_only_verified_pauses(self):
        def event(prompt):
            payload = {"hook_event_name": "UserPromptSubmit", "cwd": str(self.root), "prompt": prompt}
            result = subprocess.check_output(
                [sys.executable, "-I", SCRIPT.with_name("approval.py")],
                input=json.dumps(payload), text=True)
            return json.loads(result) if result else {}

        def context(prompt):
            return event(prompt)["hookSpecificOutput"]["additionalContext"]

        self.assertFalse(event("ordinary request"))
        self.assertIn("rs-old", context("reposcope:pause rs-old"))
        saved = self.settings.read_bytes()
        for text in ["private request", "different follow-up"]:
            output = event(text)
            self.assertNotIn("systemMessage", output)
            reminder = output["hookSpecificOutput"]["additionalContext"]
            self.assertIn("rs-old", reminder)
            self.assertNotIn(text, reminder)
        self.assertEqual(self.settings.read_bytes(), saved)
        swap = context("reposcope:pause rs-next")
        self.assertIn("rs-old", swap)
        self.assertIn("rs-next", swap)
        reminder = context("more work")
        self.assertNotIn("rs-old", reminder)
        self.assertIn("rs-next", reminder)
        self.assertIn("rs-next", context("reposcope:restore"))
        self.assertFalse(event("finished"))
        event("reposcope:pause rs-old rs-next")
        self.settings.write_text('{"skillOverrides":{"rs-old":"on","rs-next":"off"}}')
        reminder = context("follow-up")
        self.assertNotIn("rs-old", reminder)
        self.assertIn("rs-next", reminder)

    def test_hook_upgrade_preserves_custom_edits(self):
        import hashlib
        from unittest.mock import patch
        import install
        install.install(self.root)
        hook = self.root / "skills/reposcope/approval.py"
        hook.write_bytes(b"previous release")
        previous = hashlib.sha256(hook.read_bytes()).hexdigest()
        with patch.object(install, "PREVIOUS_APPROVAL", previous):
            install.install(self.root)
        self.assertEqual(hook.read_bytes(), SCRIPT.with_name("approval.py").read_bytes())
        hook.write_bytes(b"my customization")
        with self.assertRaises(ValueError):
            install.install(self.root)
        self.assertEqual(hook.read_bytes(), b"my customization")

    def test_synced_aliases_and_collisions(self):
        import os
        config = self.root / "personal"
        synced = config / "skills/synced/account/pdf"
        synced.mkdir(parents=True)
        (synced / "SKILL.md").touch()

        def submit(line):
            payload = {"hook_event_name": "UserPromptSubmit", "cwd": str(self.root),
                       "prompt": "reposcope:pause " + line}
            return subprocess.check_output(
                [sys.executable, "-I", SCRIPT.with_name("approval.py")],
                input=json.dumps(payload), text=True,
                env=dict(os.environ, CLAUDE_CONFIG_DIR=str(config)))

        self.assertEqual(submit("plugin:pdf"), "")
        self.assertEqual(submit("anthropic-skills:pdf plugin:other"), "")
        self.assertFalse(self.settings.exists())
        submit("anthropic-skills:pdf pdf")
        self.assertEqual(json.loads(self.settings.read_text())["skillOverrides"], {"pdf": "off"})
        submit("anthropic-skills:xlsx")
        self.assertEqual(self.call("status")["paused"], ["xlsx"])
        saved = self.settings.read_bytes()
        command = self.root / ".claude/commands/pdf.md"
        command.parent.mkdir()
        command.touch()
        for alias in ("pdf", "anthropic-skills:pdf"):
            self.assertIn("Ambiguous", submit(alias))
            self.assertEqual(self.settings.read_bytes(), saved)
        command.unlink()
        local = config / "skills/pdf"
        local.mkdir()
        (local / "SKILL.md").touch()
        self.assertIn("Ambiguous", submit("pdf"))
        self.assertEqual(self.settings.read_bytes(), saved)
        self.assertIn("could not confirm", submit("anthropic-skills:reposcope"))

    def approval_session(self):
        import os
        from install import install
        config = self.root / "personal"
        install(config)
        install(config)
        hooks = json.loads((config / "settings.json").read_text())["hooks"]
        self.assertEqual(len(hooks["Stop"]), 1)

        def send(text, session="first", project=None, stop=False, **extra):
            kind = "Stop" if stop else "UserPromptSubmit"
            event = dict(hook_event_name=kind, session_id=session, cwd=str(project or self.root))
            event["last_assistant_message" if stop else "prompt"] = text
            event.update(extra)
            command = hooks[kind][0]["hooks"][0]["command"]
            return subprocess.check_output(["/bin/sh", "-c", command],
                                           input=json.dumps(event), text=True, env=dict(os.environ, CLAUDE_CONFIG_DIR=str(config)))
        return send

    def test_yes_swap_restore_and_one_use(self):
        send = self.approval_session()
        question = "\nApply this selection? Reply yes to approve."
        send("Keep Excel.\nRepoScope pause list: pdf" + question, stop=True)
        self.assertFalse(self.settings.exists())
        self.assertEqual(send("yes", session="other"), "")
        self.assertIn("saved", send(" Yes "))
        self.assertEqual(self.call("status")["paused"], ["pdf"])
        self.assertNotIn("saved", send("yes"))
        send("RepoScope pause list: xlsx" + question, stop=True)
        send("yes")
        self.assertEqual(self.call("status")["paused"], ["xlsx"])
        send("RepoScope restore all" + question, stop=True)
        send("yes")
        self.assertEqual(self.call("status")["paused"], [])
        self.assertEqual(send("yes"), "")

    def test_unrelated_or_stale_yes(self):
        send = self.approval_session()
        proposal = "RepoScope pause list: pdf\nApply this selection? Reply yes to approve."
        for answer in ("no", "yes please", "adjust", "other"):
            send(proposal, stop=True)
            send(answer)
            self.assertEqual(send("yes"), "")
        for unrelated in ("Install it?", proposal + "\nAnything else?", proposal + "\n" + proposal):
            send(proposal, stop=True)
            send(unrelated, stop=True)
            self.assertEqual(send("yes"), "")
        send(proposal, stop=True, agent_id="child")
        self.assertEqual(send("yes"), "")
        send(proposal, stop=True)
        self.assertIn("expired", send("yes", project=self.root / "personal"))
        send(proposal, stop=True)
        pending, = (self.root / "personal/reposcope-pending").glob("*.json")
        data = json.loads(pending.read_text())
        data["time"] = 0
        pending.write_text(json.dumps(data))
        self.assertIn("expired", send("yes"))
        self.assertFalse(self.settings.exists())
        send(proposal, stop=True)
        self.call("apply", "docs")
        self.assertIn("project changed", send("yes"))
        self.assertEqual(self.call("status")["paused"], ["docs"])

    def test_keep_exceptions(self):
        send = self.approval_session()
        proposal = "RepoScope pause list: pdf pptx xlsx\nApply this selection? Reply yes to approve."
        send(proposal, stop=True)
        self.assertIn("Excluded from pausing: pdf", send("yes, but keep the PDF skill active"))
        self.assertEqual(self.call("status")["paused"], ["pptx", "xlsx"])
        send(proposal, stop=True)
        send("YES but keep Excel and PowerPoint enabled.")
        self.assertEqual(self.call("status")["paused"], ["pdf"])
        send(proposal, stop=True)
        send("yes, keep anthropic-skills:pdf, xlsx, and pptx active")
        self.assertEqual(self.call("status")["paused"], [])
        self.assertEqual(send("yes, but keep pdf"), "")

    def test_keep_rejects_partial_and_ambiguous_requests(self):
        send = self.approval_session()
        self.call("apply", "old")
        saved = self.settings.read_bytes()
        for phrase in ("PDF and missing", "Excel", "PDF active and install something",
                       "pdf but disable pptx", "pdf?", "plugin:pdf"):
            send("RepoScope pause list: pdf pptx excel xlsx\nApply this selection? Reply yes to approve.", stop=True)
            self.assertIn("could not confirm", send("yes, but keep " + phrase))
            self.assertNotIn("saved", send("yes"))
            self.assertEqual(self.settings.read_bytes(), saved)
        self.assertEqual(self.call("status")["paused"], ["old"])

    def test_combined_approval(self):
        send = self.approval_session()
        for skill in ("pdf", "xlsx", "pptx"):
            folder = self.root / "personal/skills/synced/account" / skill
            folder.mkdir(parents=True)
            (folder / "SKILL.md").touch()
        proposal = "RepoScope pause list: pdf pptx\nApply this selection? Reply yes to approve."
        send(proposal, stop=True)
        result = send("yes, but keep PDF active and pause Excel too")
        self.assertIn("Excluded from pausing: pdf", result)
        self.assertEqual(self.call("status")["paused"], ["pptx", "xlsx"])
        send(proposal, stop=True)
        send("Yes, pause anthropic-skills:xlsx and keep PDF and PowerPoint enabled.")
        self.assertEqual(self.call("status")["paused"], ["xlsx"])
        send(proposal, stop=True)
        send("yes, pause Excel too")
        self.assertEqual(self.call("status")["paused"], ["pdf", "pptx", "xlsx"])

    def test_invalid_combined_approval_is_atomic(self):
        send = self.approval_session()
        for skill in ("pdf", "excel", "xlsx"):
            folder = self.root / ".claude/skills" / skill
            folder.mkdir(parents=True)
            (folder / "SKILL.md").touch()
        self.call("apply", "old")
        saved = self.settings.read_bytes()
        for name in ("pdf", "nonexistent", "excel", "unknown:skill", "reposcope",
                     "xlsx and nonexistent", "xlsx and install foo", "xlsx and pause pdf"):
            send("RepoScope pause list: pdf pptx\nApply this selection? Reply yes to approve.", stop=True)
            self.assertIn("could not confirm", send("yes, but keep PDF active and pause " + name))
            self.assertEqual(self.settings.read_bytes(), saved)
            self.assertNotIn("saved", send("yes"))
        self.assertEqual(self.call("status")["paused"], ["old"])

    def test_project_keep_across_sessions_restore_and_forget(self):
        send = self.approval_session()
        question = "\nApply this selection? Reply yes to approve."
        send("RepoScope pause list: pdf pptx" + question, stop=True)
        result = send("yes, but always keep PDF active for this project")
        self.assertIn("Always keep in this project: pdf", result)
        self.assertEqual(self.call("status")["paused"], ["pptx"])
        self.assertIn("pdf", send("change focus", session="other"))
        send("RepoScope pause list: xlsx" + question, stop=True, session="other")
        send("yes", session="other")
        self.assertEqual(self.call("status")["paused"], ["xlsx"])
        self.assertIn("always kept", send("reposcope:pause pdf"))
        self.call("apply", "PDF", fails=True)
        self.assertEqual(self.call("status")["paused"], ["xlsx"])
        send("reposcope:restore")
        self.assertEqual(self.call("status")["alwaysKeep"], ["pdf"])
        self.assertEqual(self.call("status")["paused"], [])
        other = self.root / "another"
        other.mkdir()
        self.assertEqual(send("hello", project=other), "")
        self.assertIn("saved", send("reposcope:pause pdf", project=other))
        self.assertIn("removed", send("reposcope:forget pdf"))
        self.assertEqual(self.call("status")["alwaysKeep"], [])
        self.assertFalse((self.root / ".claude/reposcope.local.json").exists())
        self.assertIn("saved", send("reposcope:pause pdf"))

    def test_preference_only_and_legacy_state(self):
        send = self.approval_session()
        proposal = "RepoScope pause list: pdf\nApply this selection? Reply yes to approve."
        send(proposal, stop=True)
        send("yes, but always keep PDF active for this project")
        self.assertFalse(self.settings.exists())
        self.assertIn("pdf", send("hello"))
        send("reposcope:forget PDF")
        self.call("apply", "pdf")
        send(proposal, stop=True)
        send("yes, but always keep PDF active for this project")
        self.assertEqual(self.call("status")["paused"], [])
        self.assertEqual(self.call("status")["alwaysKeep"], ["pdf"])
        send("RepoScope pause list: pdf pptx\nApply this selection? Reply yes to approve.", stop=True)
        self.assertIn("could not confirm", send("yes"))
        self.assertEqual(self.call("status")["paused"], [])

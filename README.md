# RepoScope

**Tell Claude Code what you want to build. RepoScope helps you find the skills for it.**

RepoScope recommends skills you already have and explains where each fits. When your project needs a capability your installed skills don’t cover, it searches public sources for candidates and shows you the evidence. You decide what to use and what to install.

## Short demo

After [installing RepoScope](#quick-start), start a fresh Claude Code conversation and try this brief:

> I get a sales workbook every month. I want a one-page PDF for the team and a Power BI model with DAX measures. Which skills would you use?

In a live test of this workflow, RepoScope found two matches locally and one gap:

| Project need | What RepoScope found |
| --- | --- |
| Check the monthly workbooks | The installed Excel skill (`xlsx`) could inspect sheet layouts, column types and changes between months. |
| Create the one-page report | The installed PDF skill (`pdf`) could generate the report. |
| Model the data in Power BI | The installed shortlist lacked DAX and TMDL coverage. RepoScope searched online and surfaced Microsoft’s `semantic-model-authoring` skill. |

For the online candidate, RepoScope opened Microsoft’s skill instructions and repository README. It found support for DAX measures and editing local TMDL model files. Claude Code installation compatibility was still an open question in that run. You can inspect the same sources yourself. [Skill instructions](https://github.com/microsoft/skills-for-fabric/blob/main/skills/semantic-model-authoring/SKILL.md) · [Publisher README](https://github.com/microsoft/skills-for-fabric/blob/main/README.md)

**Try a follow-up:** “Let’s do just the workbook and PDF for now. Save the Power BI decision for later.” RepoScope can revise the local selection as your project changes. Installing an online candidate requires separate approval of its source, scope and access.

Your shortlist depends on your installed skills. Online discovery uses Claude’s available web tools. You can also ask directly: “Find a skill for authoring Power BI models and show me why it fits.”

## Quick start

You'll need Python 3.9+ and a version of Claude Code that supports [skill overrides](https://code.claude.com/docs/en/skills) and [startup hooks](https://code.claude.com/docs/en/hooks#sessionstart).

```sh
git clone https://github.com/Stephycodings/RepoScope.git
cd RepoScope
python3 install.py
```

Start a fresh Claude Code session in your project root and describe the project. No slash command is required. You can preview recommendations in this trusted checkout. Run the installer for the approval commands.

| What you want | What to type in Claude Code |
| --- | --- |
| Start a project | “Build a dashboard for my cycling workouts.” |
| Change focus | `/reposcope Now focus on accessibility testing` |
| Compare online skills | “Find Claude Code skills for Playwright testing.” |
| Approve the displayed selection | `yes` |
| Approve with an exception | `yes, but keep the PDF skill active` |
| Keep one skill and pause another | `yes, but keep PDF active and pause Excel too` |
| Keep PDF available across this project | `yes, but always keep PDF active for this project` |
| Forget a saved preference | `reposcope:forget pdf` |
| Preview a restore | `/reposcope restore` |
| Apply a full pause list | `reposcope:pause slide-design wordpress` |
| Restore all RepoScope pauses | `reposcope:restore` |
| Check active skills | `/skills` |

## Switch in the same conversation

Review the proposed pause list. Reply **yes** to apply it as shown, or adjust it in the same reply. Suppose RepoScope proposes pausing `pdf pptx` and you have Excel installed.

| Your reply | Skills RepoScope pauses |
| --- | --- |
| `yes` | PDF and PowerPoint |
| `yes, but keep the PDF skill active` | PowerPoint |
| `yes, pause Excel too` | PDF, PowerPoint and Excel |
| `yes, but keep PDF active and pause Excel too` | PowerPoint and Excel |
| `yes, keep PDF and PowerPoint enabled` | None |

Use **keep** for names in the proposed list. Use **pause** to add installed personal, project or synced skills. You can give the two lists in either order. RepoScope checks the standard skill folders for additional pauses. Matching ignores case and accepts Excel for `xlsx`, Word for `docx` and PowerPoint for `pptx` when unambiguous. You can also use a full synced name like `anthropic-skills:pdf`. Ordinary keep and pause adjustments apply to this selection only.

If a name is unknown or ambiguous, or you ask to keep and pause the same skill, the whole request is declined. Ask for a fresh proposal to try again. Installation requires a separate decision.

RepoScope recognizes a specific two-line footer at the end of Claude’s reply. The next prompt must arrive in the same session and project within 10 minutes, with unchanged local skill overrides and pause state. Any other reply discards the proposal. If you see no confirmation, ask for a fresh proposal or check `/skills`.

The explicit commands still work without a pending proposal. Send `reposcope:pause data` to focus on layout, then `reposcope:pause layout` to bring data back and pause layout. Each selection replaces the entire list. Use `reposcope:restore` to clear it. Verify names first, since the helper cannot confirm every skill is installed.

### Remember a project preference

Reply **“yes, but always keep PDF active for this project”** to a pending selection. RepoScope applies the rest of the proposal and saves PDF in this project's `alwaysKeep` list. You can name multiple skills, for example `yes, but always keep PDF and Excel active for this project`.

On later turns and in fresh sessions, RepoScope excludes these skills from pause recommendations. If a proposal or direct pause command still tries to disable one, RepoScope rejects the change. The preference keeps a skill available without requiring Claude to use it or overriding restrictions set outside RepoScope.

`reposcope:restore` clears pauses and preserves preferences. To let RepoScope pause PDF again, send `reposcope:forget pdf` in the project root. This removes only that preference and leaves the current pause list alone.

### Synced skills

RepoScope recognizes [Claude’s reserved sync prefix](https://code.claude.com/docs/en/skills#names-reserved-for-synced-skills). It invokes a synced skill by its full name, such as `anthropic-skills:pdf`, and proposes the short project key `pdf` for a pause. The approval hook accepts either spelling and stores one short key. It leaves other plugin namespaces alone.

The hook checks standard personal and project skill folders and command filenames for matching short names before pausing a detected synced skill. This check cannot catch every alias, nested command or managed restriction. Resolve uncertain matches in `/skills`. Review the full proposed list before approving a swap.

## How it works

1. **Kickoff.** A small shell command prints a reminder to Claude at session startup. Claude decides whether the conversation describes a new project. Routine maintenance should skip the review. If Claude misses a brief, use `/reposcope`.
2. **Discovery.** Claude uses available web tools when a useful skill is missing. The [skill](.claude/skills/reposcope/SKILL.md) includes the discovery rules directly. A recommendation requires inspecting the original SKILL.md and a publisher README or plugin manifest, with links to both. Search snippets alone are insufficient. This checks documented capabilities and does not establish that running the code is safe. Ask to stay offline to skip searches. Claude's tool permissions still apply.
3. **Approval.** RepoScope checks the local pause record using Glob and Read. A [Stop hook](https://code.claude.com/docs/en/hooks#stop) reads the final reply locally and records only the proposed names, project directory, timestamp and a fingerprint of the selection in a per-session file under `~/.claude/reposcope-pending/`. The UserPromptSubmit hook consumes it on the next message. An abandoned file can remain on disk after expiry, but cannot authorize a change. Only exact approval messages change settings. On ordinary turns in a scoped project, the hook checks the pause record against local overrides and supplies a reminder containing the confirmed paused skill names and project preferences. It does not copy your prompt or skill bodies into that reminder, log them or send them to an external service. The approval path uses no Claude Bash tool. Existing Bash protections remain active. Installation requires separate confirmation covering the source and scope. The Python helper applies changes directly if invoked by hand.
4. **Restore.** RepoScope tracks the names it paused and removes those overrides when you restore. It stops if it detects conflicting local overrides.

## Files and limits

The [installer](install.py) copies the skill to `~/.claude/skills/reposcope/` and merges startup and approval entries into `~/.claude/settings.json`. To upgrade, pull the changes and rerun `python3 install.py`. The installer recognizes unmodified earlier releases by their SHA-256 digests, preserves custom guides and refuses to overwrite customized skill files. It respects `CLAUDE_CONFIG_DIR`. It uses only the Python standard library.

Each project's approved selection stays local. Keep these files out of version control.

| File | Purpose |
| --- | --- |
| `.claude/settings.local.json` | Claude Code visibility overrides |
| `.claude/reposcope.local.json` | Current pauses and saved always-keep preferences |

Settings must be strict JSON and may be reformatted. Avoid simultaneous edits. Marketplace plugin skills have separate controls. Newly installed skills remain available until reviewed. In Claude Code 2.1.335, the next turn reflected changes to project skill invocation in a live test.

### What happens to earlier instructions?

Claude Code [keeps loaded skill text in context](https://code.claude.com/docs/en/skills). Disabling invocation prevents future calls. To reduce interference from earlier calls, RepoScope asks Claude to stop following paused instructions, including formatting and tool requests, while retaining user requirements and project facts. On swap or restore, it asks Claude to wait for a fresh invocation before using a returning skill. Ordinary reminders stop once both pauses and preferences are empty.

This is a behavioral safeguard. It cannot erase history, guarantee compliance or undo a previous tool action. For strict separation, start a clean conversation after applying your selection.

To uninstall, send `reposcope:restore` in affected projects first. Remove the RepoScope reminder from `hooks.SessionStart` and the entry pointing to `reposcope/approval.py` from both `hooks.UserPromptSubmit` and `hooks.Stop` in your personal settings. Then remove the personal `skills/reposcope` folder. Leave unrelated hooks intact.

## Development

```sh
python3 -m unittest -v
python3 .claude/skills/reposcope/scope.py status
```

The tests use temporary directories. The status command reads the current project's overrides without changing them.

### Live check for stale instructions

In a disposable Claude Code project, create two project skills. Have `rs-data` prefix every reply with `DATA-731` and `rs-layout` end every reply with `LAYOUT-824`. Use one conversation for all steps. Ask an ordinary follow-up question after each line and check the formatting of the answer.

| Message | Expected follow-up formatting |
| --- | --- |
| `/rs-data` | Data prefix |
| `reposcope:pause rs-data` | Neither marker |
| `/rs-layout` | Layout suffix only |
| `reposcope:pause rs-layout` | Neither marker until data is invoked again |
| `/rs-data` | Data prefix only |
| `reposcope:restore` | Data prefix continues, layout suffix stays inactive |

Check the follow-up answers separately from the confirmation messages, which may quote the old formatting when describing the change.

## Contributing and license

See the [contributor guide](CONTRIBUTING.md) for local testing and pull requests. RepoScope uses the [MIT License](LICENSE).

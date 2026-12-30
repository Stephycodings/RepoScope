# Contributing to RepoScope

A useful bug report includes the project brief, the skills you expected to keep or pause, and what Claude Code actually did. Include your Claude Code and Python versions. A short transcript with invented project names usually suffices.

## Run the tests

From the repository root, use Python 3.9 or later.

```sh
python3 -m unittest -v
```

The tests exercise the installer and project settings in temporary directories. You can also try the [short demo](README.md#short-demo) in a disposable Claude Code project.

## Find the code

| If you are changing | Start here |
| --- | --- |
| Recommendations and the wording of proposals | [.claude/skills/reposcope/SKILL.md](.claude/skills/reposcope/SKILL.md) |
| Approval replies, pending selections and hook messages | [approval.py](.claude/skills/reposcope/approval.py) |
| Project settings, preferences and restore behavior | [scope.py](.claude/skills/reposcope/scope.py) |
| Installation or upgrades | [install.py](install.py) |

## Open a pull request

Create a branch from `main`. Keep the patch focused and describe a concrete before-and-after example. For behavior changes, include a regression test in [test_scope.py](test_scope.py) and report the test command you ran.

If you change a file copied by the installer, check the upgrade path from the previous release. The installer uses file digests to distinguish a shipped version from a user's local edits. For hook changes, include the approval message and resulting project pause list in your test evidence.

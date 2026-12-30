# Five-person Claude Code pilot

Allow 15 minutes. Each tester needs private repository access, Claude Code, and two or more installed skills they can use in a disposable project. Follow the [installation guide](../../README.md#quick-start).

- [ ] Pick a small task and two relevant skill names from `/skills`. Write down one short prompt you can repeat, such as “List the three columns for a weekly sales tracker.”
- [ ] Before pausing anything, open a fresh conversation in the disposable project. Run `/context` and record the displayed context tokens. Send your prompt and note whether the answer is usable.
- [ ] Ask RepoScope to keep the skill needed for your task and recommend pauses. Review the names, approve the selection, and check `/skills`.
- [ ] Start another fresh conversation in the same project with the same model, files and prompt. Run `/context` at the same point as before. Record both counts, even if the second is higher. These readings measure starting context. Record any separate usage reading under its own label.
- [ ] In that conversation, change the deliverable so it needs a paused skill. Approve the swap and check that the returning skill runs. Finish with `reposcope:restore`.
- [ ] Comment on the pilot issue you tried. Include Claude Code version, model, skill names, before/after counts (or “unavailable”), and one sentence on what worked or confused you. Use sample data and redact private paths from screenshots.

Five testers can split the focus across setup, two usage comparisons with different skill collections, skill swapping, and restore. Claim a focus in an issue comment so the maintainer can track coverage.

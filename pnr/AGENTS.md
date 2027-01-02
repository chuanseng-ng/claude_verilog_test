# Agent Instructions

The project guide is `AGENTS.md` in the repository root. The beads rules are in the root `CLAUDE.md`. Do not run `bd import` in normal work.

## Non-Interactive Shell Commands

`cp`, `mv` and `rm` may be aliased to ask for confirmation, which hangs the session. Use `cp -f`, `mv -f` and `rm -f`
(`cp -rf` and `rm -rf` for directories) after you have checked the target. For `scp` and `ssh`, use `-o BatchMode=yes`;
for `apt-get`, use `-y`; for `brew`, set `HOMEBREW_NO_AUTO_UPDATE=1`.

#!/usr/bin/env bash
# A2 probes of xezim's OWN documented behaviour (never VCS/xrun flags).
# Usage: cli_probe.sh [path-to-xezim]     Prints "<flags> -> exit=N | first diagnostic".
X="${1:-/home/cng11/Github/xezim/target/release/xezim}"; cd "$(dirname "$0")"
p(){ out=$(timeout 30 "$X" "$@" 2>&1); echo "$* -> exit=$? | $(echo "$out" | grep -i -m1 'warning\|error\|cannot\|hang-report')"; }
p --max-time 1ms long.sv         # documented cap: expect truncation at 1 ms
p long.sv                         # XZ-005 (difference) / XZ-007 (end-time wording)

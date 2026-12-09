# xezim perf finding: block-local variable in an `initial` block forces the hot loop onto the AST interpreter

xezim 0.11.5, HEAD 6d720607, core 8c196141. Found with `XEZIM_PROC_LOOP_STATS=1` on bench/crosstool b3_memory:
`[PROC-LOOP] ... compiled=false reason=ident_lookup`. `XEZIM_PROBE_IDENT=1` names the identifier (`rnd`).

Two files, identical except where `rnd` is declared (block-local in the `initial` vs module scope):

    xezim --simulate min_nofn_local.sv    -s t     # compiled=false reason=ident_lookup, ~1.9 s for 200 000 iterations
    xezim --simulate min_nofn_modscope.sv -s t     # compiled=true,                       ~0.11 s

`min_ident_lookup.sv` is the 2 000 000-iteration variant with an LFSR function (`-DLOCAL` selects block-local):
16.2 s block-local vs 0.34 s module-scope (47x), identical checksum `000f41d4218651c1`.
Declaration forms `logic x;`, `logic x = init;`, `automatic`, `static`, `int unsigned x;` all fall back (tested on the LFSR variant).
Effect on b3_memory (large): 32.9 s -> 0.75 s on the same host after moving three declarations to module scope.
Pure source-level change, same checksum. No xezim edits were made; this is a report, not a patch.
Pointer: src/compiler/bytecode.rs `ident_lookup` bail (~line 15703), after `lookup_param_value` and `compile_packed_member_read`
fail for a block-local declared in an unnamed initial block.

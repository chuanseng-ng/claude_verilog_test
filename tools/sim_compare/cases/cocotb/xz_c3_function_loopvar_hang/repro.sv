// XZ-C3: a function whose for-loop variable has the same name as the CALLER's for-loop variable, and whose
// loop bound is a module parameter, never returns.  Same code with a literal bound, or a different loop
// variable name (module ctrl_rename), completes.  Distilled from rtl/soc/axi4_crossbar.sv decode()
// (`for (int unsigned s = 0; s < N_SLAVES; s++)`) called from always_comb loops that also use `s`.
// Expected on every conforming simulator (IEEE 1800-2017 12.7.1, 13.4): prints "finished r=2".
module repro_m #(parameter int unsigned N = 2);
  int unsigned r;
  function automatic int unsigned f(input int unsigned x);
    f = 0;
    for (int unsigned s = 0; s < N; s++) f = f + 1;     // parameter bound, loop variable named s
  endfunction
  initial begin
    for (int unsigned s = 0; s < 3; s++) r = f(s);      // caller's loop variable is also named s
    $display("finished r=%0d", r);
  end
endmodule
module repro; repro_m u (); endmodule

// controls: both finish on xezim
module ctrl_literal_m;
  int unsigned r;
  function automatic int unsigned f(input int unsigned x);
    f = 0;
    for (int unsigned s = 0; s < 2; s++) f = f + 1;     // literal bound
  endfunction
  initial begin for (int unsigned s = 0; s < 3; s++) r = f(s); $display("ctrl_literal finished r=%0d", r); end
endmodule
module ctrl_literal; ctrl_literal_m u (); endmodule

module ctrl_rename_m #(parameter int unsigned N = 2);
  int unsigned r;
  function automatic int unsigned f(input int unsigned x);
    f = 0;
    for (int unsigned k = 0; k < N; k++) f = f + 1;     // parameter bound, DIFFERENT loop variable name
  endfunction
  initial begin for (int unsigned s = 0; s < 3; s++) r = f(s); $display("ctrl_rename finished r=%0d", r); end
endmodule
module ctrl_rename; ctrl_rename_m u (); endmodule

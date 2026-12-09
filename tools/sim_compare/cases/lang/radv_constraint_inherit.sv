// SIMCASE top=tb expect=pass
// Constraint inheritance: derived class overrides base constraint.
// LRM §18.5.1: a derived class can add constraints; a constraint with the same
// name overrides the base's constraint of that name.
// Expect: v always in [5:15] (derived constraint wins).
class base_t;
  rand int v;
  constraint c_range { v inside {[1:10]}; }
endclass

class derived_t extends base_t;
  constraint c_range { v inside {[5:15]}; } // overrides base c_range
endclass

module tb;
  base_t    h;        // base handle
  derived_t d;
  int fail;
  initial begin
    d    = new;
    h    = d;         // base handle pointing at derived object
    fail = 0;
    for (int i = 0; i < 50; i++) begin
      void'(h.randomize());
      if (!(h.v inside {[5:15]})) begin
        $display("TEST FAIL: v=%0d not in [5:15] iter %0d", h.v, i);
        fail = 1;
      end
    end
    if (!fail) $display("TEST PASS");
  end
endmodule

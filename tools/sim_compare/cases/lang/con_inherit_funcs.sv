// SIMCASE top=tb timeout=60
// Constraint inheritance: derived class overrides a same-named constraint; extern constraint; function call in a constraint;
// unique; rand packed struct and rand enum; static constraint block; constraint_mode on inherited block.
typedef enum bit [1:0] {A=0, B=1, C=2, D=3} e_t;
typedef struct packed { bit [3:0] hi; bit [3:0] lo; } ps_t;
class base;
  rand bit [7:0] v;
  rand e_t e;
  rand ps_t ps;
  rand bit [3:0] u[4];
  constraint c_v { v inside {[1:10]}; }
  constraint c_e;
  constraint c_ps { ps.hi == 4'hA; ps.lo < 4; }
  constraint c_u { unique {u}; }
  function bit [7:0] lim(); return 8'd5; endfunction
endclass
constraint base::c_e { e inside {B, C}; }
class der extends base;
  constraint c_v { v inside {[100:110]}; }          // overrides base::c_v
  constraint c_f { v >= lim() + 95; }               // function call in constraint
endclass
module tb;
  int fails = 0; base b = new(); der d = new(); base bh;
  initial begin
    repeat (300) begin
      if (!b.randomize()) begin fails++; $display("b rand failed"); break; end
      if (!(b.v inside {[1:10]})) begin fails++; $display("base v=%0d", b.v); end
      if (!(b.e inside {B, C})) begin fails++; $display("e=%0d", b.e); end
      if (b.ps.hi != 4'hA || b.ps.lo >= 4) begin fails++; $display("ps=%h", b.ps); end
      for (int i = 0; i < 4; i++) for (int j = i+1; j < 4; j++) if (b.u[i] == b.u[j]) begin fails++; $display("unique"); end
    end
    bh = d;
    repeat (300) begin
      if (!bh.randomize()) begin fails++; $display("d rand failed"); break; end
      if (!(d.v inside {[100:110]})) begin fails++; $display("derived v=%0d (override not applied)", d.v); end
    end
    d.c_v.constraint_mode(0);
    repeat (50) begin
      if (!d.randomize()) begin fails++; $display("d rand 2 failed"); break; end
      if (d.v < 100) begin fails++; $display("v=%0d with only c_f", d.v); end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

// SIMCASE top=tb timeout=60
// inside (sets/ranges/array/negated), dist support (no value outside dist set), implication and if-else.
class c;
  rand bit [7:0] a, b, d, e;
  rand bit mode;
  rand bit [7:0] lst;
  bit [7:0] allow[4] = '{2, 4, 6, 8};
  constraint c_a { a inside {[5:9], 20, [100:102]}; }
  constraint c_b { !(b inside {[0:249]}); }
  constraint c_lst { lst inside {allow}; }
  constraint c_d { d dist {1 := 1, [10:12] := 1, 50 :/ 3}; }
  constraint c_imp { mode -> e == 7; }
  constraint c_el  { if (mode) e < 8; else e >= 200; }
endclass
module tb;
  int fails = 0; c o = new();
  initial begin
    repeat (2000) begin
      if (!o.randomize()) begin fails++; $display("randomize failed"); break; end
      if (!(o.a inside {[5:9], 20, [100:102]})) begin fails++; $display("a=%0d", o.a); end
      if (o.b < 250) begin fails++; $display("b=%0d", o.b); end
      if (!(o.lst inside {2,4,6,8})) begin fails++; $display("lst=%0d", o.lst); end
      if (!(o.d inside {1, [10:12], 50})) begin fails++; $display("d=%0d", o.d); end
      if (o.mode && o.e != 7) begin fails++; $display("imp e=%0d", o.e); end
      if (o.mode && !(o.e < 8)) begin fails++; $display("chk line %0d", `__LINE__); end
      if (!o.mode && !(o.e >= 200)) begin fails++; $display("else e=%0d", o.e); end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

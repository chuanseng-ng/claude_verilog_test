// SIMCASE top=tb timeout=60
// inline with (incl. local:: scope), pre_randomize/post_randomize hooks and order, randomize() returns 0 on unsat
// and leaves values untouched, std::randomize on locals, scope-variable randomize() with.
class c;
  rand bit [7:0] a;
  int pre_n, post_n, order;
  int pre_at, post_at;
  constraint c_a { a inside {[1:200]}; }
  function void pre_randomize();  pre_n++;  pre_at  = ++order; endfunction
  function void post_randomize(); post_n++; post_at = ++order; endfunction
endclass
module tb;
  int fails = 0; c o = new();
  bit [7:0] lim, x, y;
  int k;
  initial begin
    if (!o.randomize()) begin fails++; $display("chk line %0d", `__LINE__); end
    if (o.pre_n != 1 || o.post_n != 1 || o.pre_at != 1 || o.post_at != 2) begin fails++; $display("hooks pre=%0d post=%0d", o.pre_at, o.post_at); end
    lim = 50;
    repeat (200) begin
      if (!o.randomize() with { a > local::lim; }) begin fails++; $display("with failed"); break; end
      if (o.a <= 50) begin fails++; $display("local::lim ignored a=%0d", o.a); end
    end
    o.a = 77;
    k = o.post_n;
    if (o.randomize() with { a > 250; }) begin fails++; $display("unsat returned 1"); end
    if (o.a != 77) begin fails++; $display("a modified by failed randomize: %0d", o.a); end
    if (o.post_n != k) begin fails++; $display("post_randomize called on failed randomize"); end
    repeat (200) begin
      if (!std::randomize(x, y) with { x inside {[3:5]}; y == x + 1; }) begin fails++; $display("std::randomize"); break; end
      if (!(x inside {[3:5]}) || y != x + 1) begin fails++; $display("std x=%0d y=%0d", x, y); end
    end
    if (std::randomize(x) with { x > 10; x < 5; }) begin fails++; $display("std unsat returned 1"); end
    repeat (50) begin
      if (!randomize(x) with { x == 9; }) begin fails++; $display("scope randomize"); break; end
      if (x != 9) begin fails++; $display("chk line %0d", `__LINE__); end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

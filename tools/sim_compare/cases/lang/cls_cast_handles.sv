// SIMCASE top=tb timeout=60
// $cast success/fail, null handles, handle equality, class-typed compare, static members and methods.
class base; int id; static int count = 0;
  function new(); count++; id = count; endfunction
  static function int get_count(); return count; endfunction
endclass
class derA extends base; endclass
class derB extends base; endclass
module tb;
  int fails = 0;
  base b; derA a; derB c; base n;
  initial begin
    if (base::get_count() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    a = new(); c = new();
    if (base::count != 2) begin fails++; $display("count=%0d", base::count); end
    b = a;
    if (!$cast(a, b)) begin fails++; $display("legal downcast failed"); end
    b = c;
    if ($cast(a, b)) begin fails++; $display("illegal downcast succeeded"); end
    if (a == null) begin fails++; $display("failed $cast must leave dest unchanged"); end
    n = null;
    if (b == c) ; else begin fails++; $display("chk line %0d", `__LINE__); end
    if (b != c) begin fails++; $display("chk line %0d", `__LINE__); end
    if (b == a) begin fails++; $display("chk line %0d", `__LINE__); end
    if (n != null) begin fails++; $display("chk line %0d", `__LINE__); end
    b = new();
    if (b.id != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    if (base::get_count() != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    if (b.get_count() != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

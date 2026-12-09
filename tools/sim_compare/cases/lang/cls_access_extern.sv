// SIMCASE top=tb timeout=60
// extern methods, local/protected access via derived class, this/super chaining, default args, ref args, static task.
class a;
  protected int prot = 3;
  local int priv = 4;
  int pub = 5;
  extern function int sum(int k = 10);
  extern virtual task bump(ref int x);
  function int getpriv(); return priv; endfunction
endclass
function int a::sum(int k = 10); return prot + priv + pub + k; endfunction
task a::bump(ref int x); x += 1; #1; x *= 2; endtask
class b extends a;
  function int getprot(); return prot; endfunction
  virtual task bump(ref int x); super.bump(x); x += 100; endtask
endclass
module tb;
  int fails = 0; int v; a ha; b hb;
  initial begin
    ha = new(); hb = new();
    if (ha.sum() != 22) begin fails++; $display("sum=%0d", ha.sum()); end
    if (ha.sum(0) != 12) begin fails++; $display("chk line %0d", `__LINE__); end
    if (hb.getprot() != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    if (hb.getpriv() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    v = 1; ha = hb; ha.bump(v);
    if (v != 104) begin fails++; $display("v=%0d", v); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

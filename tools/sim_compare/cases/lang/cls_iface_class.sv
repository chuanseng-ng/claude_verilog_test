// SIMCASE top=tb timeout=60
// Interface classes (LRM 8.26): implements, multiple interfaces, extends, $cast to interface class handle.
interface class printable;
  pure virtual function string to_str();
endclass
interface class comparable #(type T = int);
  pure virtual function bit eq(T o);
endclass
interface class both extends printable;
  pure virtual function int id();
endclass
class item implements both, comparable#(item);
  int v;
  function new(int v); this.v = v; endfunction
  virtual function string to_str(); return $sformatf("item(%0d)", v); endfunction
  virtual function int id(); return v; endfunction
  virtual function bit eq(item o); return o.v == v; endfunction
endclass
class other implements printable;
  virtual function string to_str(); return "other"; endfunction
endclass
module tb;
  int fails = 0;
  printable p;
  both b;
  comparable#(item) c;
  item i1, i2;
  other o;
  initial begin
    i1 = new(5); i2 = new(5);
    p = i1;
    if (p.to_str() != "item(5)") begin fails++; $display("%s", p.to_str()); end
    b = i1;
    if (b.id() != 5) begin fails++; $display("chk line %0d", `__LINE__); end
    c = i1;
    if (!c.eq(i2)) begin fails++; $display("chk line %0d", `__LINE__); end
    o = new();
    p = o;
    if (p.to_str() != "other") begin fails++; $display("chk line %0d", `__LINE__); end
    // dynamic cast to a different interface class
    p = i1;
    if (!$cast(b, p)) begin fails++; $display("cast printable->both failed"); end
    p = o;
    if ($cast(b, p)) begin fails++; $display("cast other->both should fail"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

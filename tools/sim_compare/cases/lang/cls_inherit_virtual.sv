// SIMCASE top=tb timeout=60
// Inheritance, virtual dispatch, super calls, pure virtual abstract class, polymorphic array.
virtual class shape;
  string name;
  function new(string n); name = n; endfunction
  pure virtual function int area();
  virtual function string kind(); return "shape"; endfunction
  function string nonvirt(); return "base_nv"; endfunction
  function string desc(); return {name, ":", kind()}; endfunction
endclass
class rect extends shape;
  int w, h;
  function new(string n, int w, int h); super.new(n); this.w = w; this.h = h; endfunction
  virtual function int area(); return w*h; endfunction
  virtual function string kind(); return "rect"; endfunction
  function string nonvirt(); return "rect_nv"; endfunction
endclass
class square extends rect;
  function new(string n, int s); super.new(n, s, s); endfunction
  virtual function string kind(); return {"sq/", super.kind()}; endfunction
endclass
class circ extends shape;
  int r;
  function new(string n, int r); super.new(n); this.r = r; endfunction
  virtual function int area(); return 3*r*r; endfunction
  virtual function string kind(); return "circ"; endfunction
endclass
module tb;
  int fails = 0;
  shape arr[3];
  shape s;
  rect  r;
  initial begin
    arr[0] = rect::new("a", 3, 4);
    arr[1] = square::new("b", 5);
    arr[2] = circ::new("c", 2);
    if (arr[0].area() != 12) begin fails++; $display("rect area %0d", arr[0].area()); end
    if (arr[1].area() != 25) begin fails++; $display("sq area %0d", arr[1].area()); end
    if (arr[2].area() != 12) begin fails++; $display("circ area %0d", arr[2].area()); end
    if (arr[1].kind() != "sq/rect") begin fails++; $display("kind %s", arr[1].kind()); end
    if (arr[1].desc() != "b:sq/rect") begin fails++; $display("desc %s", arr[1].desc()); end
    if (arr[2].desc() != "c:circ") begin fails++; $display("desc %s", arr[2].desc()); end
    // non-virtual: selected by handle type
    s = arr[0];
    if (s.nonvirt() != "base_nv") begin fails++; $display("nonvirt via base %s", s.nonvirt()); end
    r = rect'(arr[0]);
    if (r.nonvirt() != "rect_nv") begin fails++; $display("nonvirt via rect %s", r.nonvirt()); end
    if (!$cast(r, arr[1])) begin fails++; $display("upcast failed"); end
    if (r.w != 5) begin fails++; $display("w=%0d", r.w); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

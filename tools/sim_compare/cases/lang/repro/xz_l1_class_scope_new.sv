// SIMCASE top=tb timeout=30
// IEEE 1800-2017 8.7 / A.2.4: class_new ::= [class_scope] new [(args)]. 'rect::new(...)' must construct a rect.
class shape; function int area(); return 0; endfunction virtual function string kind(); return "shape"; endfunction endclass
class rect extends shape;
  int w, h;
  function new(int w, int h); this.w = w; this.h = h; endfunction
  virtual function string kind(); return "rect"; endfunction
endclass
module tb;
  shape s; rect r;
  initial begin
    r = rect::new(3, 4);
    if (r.w != 3 || r.kind() != "rect") $display("TEST FAIL: rect::new into rect handle w=%0d kind=%s", r.w, r.kind());
    else begin
      s = rect::new(5, 6);
      if (s.kind() != "rect") $display("TEST FAIL: rect::new into shape handle built kind=%s", s.kind());
      else $display("TEST PASS");
    end
    $finish;
  end
endmodule

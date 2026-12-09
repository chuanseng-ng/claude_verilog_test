// SIMCASE top=tb expect=pass
// Constructor inheritance with super.new() — 3-level hierarchy
class Base;
  int base_val;
  function new(int v);
    base_val = v;
  endfunction
  virtual function string info();
    info = $sformatf("Base(%0d)", base_val);
  endfunction
endclass

class Mid extends Base;
  int mid_val;
  function new(int bv, int mv);
    super.new(bv);
    mid_val = mv;
  endfunction
  virtual function string info();
    info = $sformatf("Mid(%0d,%0d)", base_val, mid_val);
  endfunction
endclass

class Leaf extends Mid;
  int leaf_val;
  function new(int bv, int mv, int lv);
    super.new(bv, mv);
    leaf_val = lv;
  endfunction
  virtual function string info();
    info = $sformatf("Leaf(%0d,%0d,%0d)", base_val, mid_val, leaf_val);
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic Leaf leaf = new(10, 20, 30);
    automatic Base b;

    // Check all 3 fields populated via super chain
    if (leaf.base_val !== 10) begin
      $display("TEST FAIL: base_val expected 10, got %0d", leaf.base_val); fails++;
    end
    if (leaf.mid_val !== 20) begin
      $display("TEST FAIL: mid_val expected 20, got %0d", leaf.mid_val); fails++;
    end
    if (leaf.leaf_val !== 30) begin
      $display("TEST FAIL: leaf_val expected 30, got %0d", leaf.leaf_val); fails++;
    end

    // Virtual dispatch through base handle
    b = leaf;
    if (b.info() != "Leaf(10,20,30)") begin
      $display("TEST FAIL: virtual dispatch expected 'Leaf(10,20,30)', got '%s'", b.info()); fails++;
    end

    // Mid level
    begin
      automatic Mid m = new(5, 15);
      b = m;
      if (b.info() != "Mid(5,15)") begin
        $display("TEST FAIL: Mid dispatch expected 'Mid(5,15)', got '%s'", b.info()); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

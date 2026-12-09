// SIMCASE top=tb expect=pass
// Forward typedef class declaration (mutually referencing classes)
typedef class NodeB;

class NodeA;
  NodeB next;  // forward ref: NodeA refers to NodeB before it's defined
  int val_a;
  function new(int v); val_a = v; next = null; endfunction
endclass

class NodeB;
  NodeA prev;
  int val_b;
  function new(int v); val_b = v; prev = null; endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic NodeA a = new(10);
    automatic NodeB b = new(20);

    // Cross-link
    a.next = b;
    b.prev = a;

    if (a.next.val_b !== 20) begin
      $display("TEST FAIL: a.next.val_b expected 20, got %0d", a.next.val_b); fails++;
    end
    if (b.prev.val_a !== 10) begin
      $display("TEST FAIL: b.prev.val_a expected 10, got %0d", b.prev.val_a); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Class defined in a package; instantiation across package boundary
package item_pkg;
  class Item;
    int value;
    function new(int v);
      value = v;
    endfunction
    function int doubled();
      return value * 2;
    endfunction
  endclass
endpackage

import item_pkg::Item;

module tb;
  initial begin
    Item it;
    it = new(21);
    if (it.doubled() === 42)
      $display("TEST PASS");
    else
      $display("TEST FAIL: doubled=%0d", it.doubled());
    $finish;
  end
endmodule

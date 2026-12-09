// SIMCASE top=tb expect=pass
// Interface class (pure virtual class equivalent): implements keyword
interface class Printable;
  pure virtual function string to_string();
endclass

interface class Serializable;
  pure virtual function int serialize();
endclass

class Widget implements Printable, Serializable;
  int id;
  string label;
  function new(int i, string l);
    id = i; label = l;
  endfunction
  virtual function string to_string();
    to_string = $sformatf("Widget(%0d,'%s')", id, label);
  endfunction
  virtual function int serialize();
    serialize = id * 100;
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic Widget w = new(5, "test");
    automatic Printable p;
    automatic Serializable s;

    // Assign to interface class handles
    p = w;
    s = w;

    // Call methods through interface class handles
    if (p.to_string() != "Widget(5,'test')") begin
      $display("TEST FAIL: Printable.to_string() expected 'Widget(5,''test'')', got '%s'", p.to_string()); fails++;
    end
    if (s.serialize() !== 500) begin
      $display("TEST FAIL: Serializable.serialize() expected 500, got %0d", s.serialize()); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

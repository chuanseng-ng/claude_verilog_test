// SIMCASE top=tb expect=pass
// Parameterized class extension: derived class specializing a parameterized base
class Container #(type T = int);
  protected T items[$];
  function void push(T v);  items.push_back(v);  endfunction
  function T top();         return items[$];      endfunction
  function int size();      return items.size();  endfunction
  function T pop_item();
    automatic T v = items[$];
    void'(items.pop_back());
    return v;
  endfunction
  virtual function string type_name(); return "Container";  endfunction
endclass

// Specialize for string
class StringContainer extends Container #(string);
  virtual function string type_name(); return "StringContainer"; endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    // Integer container
    begin
      automatic Container #(int) ic = new();
      ic.push(10);
      ic.push(20);
      if (ic.size() !== 2) begin
        $display("TEST FAIL: int container size expected 2, got %0d", ic.size()); fails++;
      end
      if (ic.top() !== 20) begin
        $display("TEST FAIL: int container top expected 20, got %0d", ic.top()); fails++;
      end
    end

    // String specialized container
    begin
      automatic StringContainer sc = new();
      sc.push("hello");
      sc.push("world");
      begin
        automatic string s = sc.pop_item();
        if (s != "world") begin
          $display("TEST FAIL: string pop expected 'world', got '%s'", s); fails++;
        end
      end
      begin
        automatic string s = sc.pop_item();
        if (s != "hello") begin
          $display("TEST FAIL: string pop expected 'hello', got '%s'", s); fails++;
        end
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Parameterized class: class #(type T = int) with type parameter
class Stack #(type T = int);
  local T items[$];
  function void push(T v); items.push_back(v); endfunction
  function T pop();
    if (items.size() == 0) begin
      $display("TEST FAIL: pop on empty stack");
      return T'(0);
    end
    pop = items[$];
    items.pop_back();
  endfunction
  function int size(); return items.size(); endfunction
endclass

module tb;
  int fails = 0;

  initial begin
    // Integer stack
    Stack #(int) si;
    si = new();
    si.push(10); si.push(20); si.push(30);
    if (si.size() !== 3) begin
      $display("TEST FAIL: int stack size expected 3, got %0d", si.size()); fails++;
    end
    begin
      int v;
      v = si.pop();
      if (v !== 30) begin
        $display("TEST FAIL: int pop expected 30, got %0d", v); fails++;
      end
      v = si.pop();
      if (v !== 20) begin
        $display("TEST FAIL: int pop expected 20, got %0d", v); fails++;
      end
    end

    // String stack
    begin
      Stack #(string) ss;
      ss = new();
      ss.push("hello"); ss.push("world");
      begin
        string s;
        s = ss.pop();
        if (s != "world") begin
          $display("TEST FAIL: string pop expected 'world', got '%0s'", s); fails++;
        end
        s = ss.pop();
        if (s != "hello") begin
          $display("TEST FAIL: string pop expected 'hello', got '%0s'", s); fails++;
        end
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

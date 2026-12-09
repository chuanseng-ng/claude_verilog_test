// SIMCASE top=tb expect=pass
// Named return in parameterized class with T=string drops first character in xezim.
// xezim bug #32: `func_name = string_val` in a class #(type T=string) function
// returns a string missing its first character.
// Workaround: use `return string_val;` instead of named return.
class PQueue #(type T = string);
  local T q[$];
  function void push(T v); q.push_back(v); endfunction
  // Named return -- buggy in xezim when T = string
  function T pop_named();
    pop_named = q[$];
    q.pop_back();
  endfunction
  // Explicit return -- works in all simulators
  function T pop_explicit();
    automatic T tmp = q[$];
    q.pop_back();
    return tmp;
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic PQueue #(string) q;
    q = new();
    q.push("world");
    begin
      automatic string s = q.pop_explicit();
      if (s != "world") begin
        $display("TEST FAIL: pop_explicit expected 'world', got '%s'", s); fails++;
      end
    end
    q.push("hello");
    begin
      automatic string s = q.pop_named();
      if (s != "hello") begin
        $display("TEST FAIL: pop_named expected 'hello', got '%s'", s); fails++;
      end
    end
    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Parameterized class named return: bug #31 extended cases.
// Tests named return with various T types including string, int, struct.
// xezim bug #31: named return in parameterized class with T=string drops first char.
typedef struct { int x; int y; } Pt;

class Wrap #(type T = int);
  T val;
  function new(T v); val = v; endfunction

  // Named return
  function T get_named();
    get_named = val;
  endfunction

  // Explicit return (workaround)
  function T get_explicit();
    return val;
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    // int — should work in both named and explicit
    begin
      automatic Wrap #(int) wi = new(12345);
      if (wi.get_named() !== 12345) begin
        $display("TEST FAIL: int named return expected 12345, got %0d", wi.get_named()); fails++;
      end
      if (wi.get_explicit() !== 12345) begin
        $display("TEST FAIL: int explicit return expected 12345, got %0d", wi.get_explicit()); fails++;
      end
    end

    // string — xezim bug #31: named return drops first char
    begin
      automatic Wrap #(string) ws = new("abcdef");
      begin
        automatic string named_result = ws.get_named();
        if (named_result != "abcdef") begin
          $display("TEST FAIL: string named return expected 'abcdef', got '%s' (xezim bug #31)", named_result);
          fails++;
        end
      end
      begin
        automatic string exp_result = ws.get_explicit();
        if (exp_result != "abcdef") begin
          $display("TEST FAIL: string explicit return expected 'abcdef', got '%s'", exp_result); fails++;
        end
      end
    end

    // Real
    begin
      automatic Wrap #(real) wr = new(3.14);
      if (wr.get_explicit() != 3.14) begin
        $display("TEST FAIL: real explicit expected 3.14, got %f", wr.get_explicit()); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

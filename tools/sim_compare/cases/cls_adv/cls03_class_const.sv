// SIMCASE top=tb expect=pass
// Class const and static members, class-scoped typedef
class Counter;
  static int count = 0;        // shared across all instances
  local int val;
  function new(int start = 0);
    val = start;
    count++;
  endfunction
  function int get(); return val; endfunction
  function void inc(); val++; endfunction
  static function int get_count(); return count; endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    Counter a, b, c;
    a = new(10); b = new(20); c = new(30);

    if (Counter::get_count() !== 3) begin
      $display("TEST FAIL: static count expected 3, got %0d", Counter::get_count()); fails++;
    end

    a.inc(); a.inc();
    if (a.get() !== 12) begin
      $display("TEST FAIL: a.get() expected 12, got %0d", a.get()); fails++;
    end
    // b and c unaffected
    if (b.get() !== 20 || c.get() !== 30) begin
      $display("TEST FAIL: instance isolation failed b=%0d c=%0d", b.get(), c.get()); fails++;
    end

    // Static count still 3 (no new instances)
    if (Counter::get_count() !== 3) begin
      $display("TEST FAIL: static count should still be 3, got %0d", Counter::get_count()); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

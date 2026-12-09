// SIMCASE top=tb expect=pass
// rand_mode(0) disables randomization of a specific variable.
// After a.rand_mode(0): a stays at its last assigned value; b still changes.
class pair_c;
  rand int a;
  rand int b;
  constraint c { a inside {[1:100]}; b inside {[1:100]}; }
endclass

module tb;
  pair_c obj;
  int a_initial;
  int b_changed;
  int fail;
  initial begin
    obj = new;
    void'(obj.randomize());    // first randomize to get a valid start
    obj.a.rand_mode(0);        // disable a
    a_initial = obj.a;
    b_changed = 0;
    fail = 0;
    for (int i = 0; i < 20; i++) begin
      int prev_b;
      prev_b = obj.b;
      void'(obj.randomize());
      if (obj.a !== a_initial) begin
        $display("TEST FAIL: a changed after rand_mode(0): was %0d now %0d", a_initial, obj.a);
        fail = 1;
      end
      if (obj.b !== prev_b) b_changed++;
    end
    if (fail) begin $finish; end
    if (b_changed == 0) begin
      $display("TEST FAIL: b never changed across 20 randomizations");
      $finish;
    end
    $display("TEST PASS");
  end
endmodule

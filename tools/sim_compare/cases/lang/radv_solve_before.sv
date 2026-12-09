// SIMCASE top=tb expect=pass
// solve-before: forces 'a' to be chosen first, then 'b > a' is applied.
// With a inside {[0:5]}, whenever a==0 b can be any positive value.
// Without solve-before many solvers assign max-entropy joint, which still
// satisfies b>a but we lose the forced ordering. The LRM says solve-before
// is a hint, not a semantic change to satisfiability — but all three
// reference simulators accept the syntax.  We only test: (1) syntax accepted,
// (2) all results satisfy the constraints, (3) a==0 appears at least once.
class rand_sb;
  rand int a;
  rand int b;
  constraint c_a    { a inside {[0:5]}; }
  constraint c_b    { b > a; }
  constraint c_ord  { solve a before b; }
endclass

module tb;
  rand_sb obj;
  int a_zero_count;
  int fail;
  initial begin
    obj = new;
    a_zero_count = 0;
    fail = 0;
    for (int i = 0; i < 100; i++) begin
      void'(obj.randomize());
      if (!(obj.a inside {[0:5]})) begin
        $display("TEST FAIL: a=%0d not in [0:5] iteration %0d", obj.a, i);
        fail = 1;
      end
      if (obj.b <= obj.a) begin
        $display("TEST FAIL: b=%0d not > a=%0d iteration %0d", obj.b, obj.a, i);
        fail = 1;
      end
      if (obj.a == 0) a_zero_count++;
    end
    if (fail) begin
      $finish;
    end
    if (a_zero_count == 0) begin
      $display("TEST FAIL: a never 0 across 100 randomizations (expected at least once)");
      $finish;
    end
    $display("TEST PASS");
  end
endmodule

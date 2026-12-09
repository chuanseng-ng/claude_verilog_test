// SIMCASE top=tb timeout=60
// Within ONE simulator: srandom(seed) makes an object's randomize() stream repeatable; get/set_randstate restores;
// two objects with the same seed produce the same stream (never compared across simulators).
class c; rand bit [31:0] x; endclass
module tb;
  int fails = 0; c a = new(), b = new();
  bit [31:0] s1[8], s2[8], s3[8];
  string st;
  initial begin
    a.srandom(1234);
    for (int i = 0; i < 8; i++) begin void'(a.randomize()); s1[i] = a.x; end
    a.srandom(1234);
    for (int i = 0; i < 8; i++) begin void'(a.randomize()); s2[i] = a.x; end
    foreach (s1[i]) if (s1[i] != s2[i]) begin fails++; $display("srandom repeat i=%0d", i); end
    b.srandom(1234);
    for (int i = 0; i < 8; i++) begin void'(b.randomize()); s3[i] = b.x; end
    foreach (s1[i]) if (s1[i] != s3[i]) begin fails++; $display("same seed on 2 objects differ i=%0d", i); end
    b.srandom(99);
    void'(b.randomize());
    begin bit all_same = 1; foreach (s1[i]) if (b.x != s1[i]) all_same = 0; if (all_same) begin fails++; $display("different seed gave same value"); end end
    // randstate round trip
    a.srandom(7); void'(a.randomize());
    st = a.get_randstate();
    void'(a.randomize()); s1[0] = a.x;
    a.set_randstate(st);
    void'(a.randomize());
    if (a.x != s1[0]) begin fails++; $display("set_randstate did not restore"); end
    // the value stream is not constant
    begin int distinct = 0; for (int i = 1; i < 8; i++) if (s1[i] != s1[0]) distinct++; if (distinct == 0) begin fails++; $display("constant stream"); end end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

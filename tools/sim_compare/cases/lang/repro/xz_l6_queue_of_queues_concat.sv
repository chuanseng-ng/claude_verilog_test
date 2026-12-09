// SIMCASE top=tb timeout=30
// Queue of queues: push_back of an unpacked-array concatenation {..} as a whole element (IEEE 1800-2017 7.10, 10.10), element push_back, nested sizes.
module tb;
  int fails = 0;
  int q2[$][$];
  initial begin
    q2.push_back({1, 2}); q2.push_back({3}); q2[1].push_back(4);
    if (q2.size() != 2) begin fails++; $display("outer size %0d", q2.size()); end
    if (q2[0].size() != 2) begin fails++; $display("q2[0].size=%0d expected 2", q2[0].size()); end
    if (q2[1].size() != 2) begin fails++; $display("q2[1].size=%0d expected 2", q2[1].size()); end
    if (q2[0].size() == 2 && (q2[0][0] != 1 || q2[0][1] != 2)) begin fails++; $display("q2[0] contents"); end
    if (q2[1].size() == 2 && (q2[1][0] != 3 || q2[1][1] != 4)) begin fails++; $display("q2[1] contents"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

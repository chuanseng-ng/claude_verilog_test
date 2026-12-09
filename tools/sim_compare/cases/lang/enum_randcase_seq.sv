// SIMCASE top=tb timeout=60
// enum methods (first/last/next/prev/num/name), cast int->enum, randcase support and weights tolerance, randsequence productions.
typedef enum {R, G, B, Y} col_t;
module tb;
  int fails = 0; col_t c; int cnt[3]; int n_seq;
  string trace;
  initial begin
    c = c.first(); if (c != R) begin fails++; $display("chk line %0d", `__LINE__); end
    c = c.next(); if (c != G) begin fails++; $display("chk line %0d", `__LINE__); end
    c = c.last(); if (c != Y) begin fails++; $display("chk line %0d", `__LINE__); end
    c = c.next(); if (c != R) begin fails++; $display("next wrap %s", c.name()); end
    c = c.prev(); if (c != Y) begin fails++; $display("prev wrap %s", c.name()); end
    if (c.num() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    if (c.name() != "Y") begin fails++; $display("chk line %0d", `__LINE__); end
    if (!$cast(c, 2)) begin fails++; $display("chk line %0d", `__LINE__); end if (c != B) fails++;
    if ($cast(c, 9)) begin fails++; $display("cast of out-of-range int to enum succeeded"); end
    repeat (10000) randcase
      1: cnt[0]++;
      3: cnt[1]++;
      6: cnt[2]++;
    endcase
    if (cnt[0] + cnt[1] + cnt[2] != 10000) begin fails++; $display("chk line %0d", `__LINE__); end
    if (cnt[0] < 800 || cnt[0] > 1200 || cnt[1] < 2700 || cnt[1] > 3300 || cnt[2] < 5600 || cnt[2] > 6400) begin fails++; $display("randcase %0d %0d %0d", cnt[0], cnt[1], cnt[2]); end
    trace = "";
    randsequence (main)
      main : first second third;
      first : { trace = {trace, "f"}; };
      second : { trace = {trace, "s"}; } | { trace = {trace, "s"}; };
      third : { trace = {trace, "t"}; };
    endsequence
    if (trace != "fst") begin fails++; $display("randsequence trace %s", trace); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

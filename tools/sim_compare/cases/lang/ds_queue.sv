// SIMCASE top=tb timeout=60
// Queue methods: push/pop front/back, insert, delete(i), delete(), size, slicing, concatenation, bounded queue, foreach, sort/reverse/shuffle size, find*, min/max/sum.
module tb;
  int fails = 0;
  int q[$], r[$], w[$];
  int bq[$:2];
  string sq[$];
  int e;
  initial begin
    q.push_back(2); q.push_back(3); q.push_front(1);
    if (q.size() != 3 || q[0] != 1 || q[2] != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    q.insert(1, 9);
    if (q[1] != 9 || q.size() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    q.delete(1);
    if (q[1] != 2 || q.size() != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    e = q.pop_front(); if (e != 1) begin fails++; $display("chk line %0d", `__LINE__); end
    e = q.pop_back();  if (e != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    q = {5, 6, 7, 8, 9};
    r = q[1:3];
    if (r.size() != 3 || r[0] != 6 || r[2] != 8) begin fails++; $display("slice"); end
    q = {q, 10};                       // concatenation
    if (q.size() != 6 || q[5] != 10) begin fails++; $display("chk line %0d", `__LINE__); end
    q = q[2:$];
    if (q.size() != 4 || q[0] != 7) begin fails++; $display("slice to $"); end
    q.reverse(); if (q[0] != 10 || q[3] != 7) begin fails++; $display("chk line %0d", `__LINE__); end
    q.sort();    if (q[0] != 7 || q[3] != 10) begin fails++; $display("chk line %0d", `__LINE__); end
    q.rsort();   if (q[0] != 10) begin fails++; $display("chk line %0d", `__LINE__); end
    q.shuffle(); if (q.size() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    q.sort();
    if (q.sum() != 34) begin fails++; $display("sum=%0d", q.sum()); end
    w = q.min(); if (w[0] != 7) begin fails++; $display("chk line %0d", `__LINE__); end
    w = q.max(); if (w[0] != 10) begin fails++; $display("chk line %0d", `__LINE__); end
    w = q.find with (item > 8);
    if (w.size() != 2) begin fails++; $display("find size=%0d", w.size()); end
    w = q.find_index with (item == 9);
    if (w.size() != 1 || w[0] != 2) begin fails++; $display("find_index"); end
    w = q.find_first with (item > 100);
    if (w.size() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    w = q.unique(); if (w.size() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    q.delete(); if (q.size() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    bq.push_back(1); bq.push_back(2); bq.push_back(3); bq.push_back(4);
    if (bq.size() != 3) begin fails++; $display("bounded queue size=%0d", bq.size()); end
    sq.push_back("b"); sq.push_back("a"); sq.sort();
    if (sq[0] != "a") begin fails++; $display("chk line %0d", `__LINE__); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

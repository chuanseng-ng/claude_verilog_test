// SIMCASE top=tb timeout=60
// process class (self/status/kill/await), array iterator methods with item.index, streaming pack/unpack.
module tb;
  function automatic string st(process p); return $sformatf("%0d", int'(p.status())); endfunction
  int fails = 0;
  process p1, p2;
  int a[] = '{4, 8, 15, 16, 23, 42};
  int r[$];
  bit [7:0] bytes[4];
  bit [31:0] w;
  initial begin
    fork
      begin p1 = process::self(); #100; end
      begin p2 = process::self(); #5; end
    join_none
    #1;
    if (p1.status() != process::WAITING) begin fails++; $display("p1 status %s", st(p1)); end
    p2.await();
    if (p2.status() != process::FINISHED) begin fails++; $display("p2 status %s", st(p2)); end
    p1.kill();
    if (p1.status() != process::KILLED) begin fails++; $display("p1 after kill %s", st(p1)); end
    #1;
    r = a.find_index with (item > 15);
    if (r.size() != 3 || r[0] != 3) begin fails++; $display("find_index"); end
    if (a.sum with (item.index * item) != 0*4 + 1*8 + 2*15 + 3*16 + 4*23 + 5*42) begin fails++; $display("sum with index"); end
    if (a.sum with (int'(item > 10)) != 4) begin fails++; $display("sum with cond %0d", a.sum with (int'(item > 10))); end
    w = 32'hDEADBEEF;
    {>>{bytes}} = w;
    if (bytes[0] != 8'hDE || bytes[3] != 8'hEF) begin fails++; $display("stream unpack %h", bytes[0]); end
    w = {<<8{bytes}};
    if (w != 32'hEFBEADDE) begin fails++; $display("stream reverse bytes %h", w); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

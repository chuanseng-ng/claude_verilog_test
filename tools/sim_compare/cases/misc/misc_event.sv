// SIMCASE top=tb expect=pass
// event data type: ->, @(), .triggered, merge events
module tb;
  event e1, e2;
  int cnt;

  initial begin
    cnt = 0;
    fork
      begin @(e1); cnt++; end
      begin @(e1); cnt++; end
    join_none
    ->e1;
    #1;
    if (cnt === 2 && e1.triggered)
      $display("TEST PASS");
    else
      $display("TEST FAIL: cnt=%0d triggered=%0b", cnt, e1.triggered);
    $finish;
  end
endmodule

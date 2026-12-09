// SIMCASE top=tb expect=pass
// chandle defaults to null; test basic declaration and null comparison
module tb;
  initial begin
    chandle ch;
    if (ch === null)
      $display("TEST PASS");
    else
      $display("TEST FAIL: chandle did not default to null");
    $finish;
  end
endmodule

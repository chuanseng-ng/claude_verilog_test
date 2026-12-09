// SIMCASE top=tb timeout=30
// LRM 4.7/10.4: NBA RHS sampled at evaluation, update in the NBA region.
module tb;
  int fails = 0;
  logic [3:0] a = 1, b = 2, c = 0;
  initial begin
    a <= b; b <= a;                    // swap via NBA
    #1;
    if (a !== 4'd2 || b !== 4'd1) begin fails++; $display("nba swap a=%0d b=%0d", a, b); end
    c = 5; a <= c + 1; c = 9;          // RHS sampled when statement executes
    #1;
    if (a !== 4'd6) begin fails++; $display("nba rhs sample a=%0d", a); end
    a <= #2 4'd11;                     // intra-assignment delay on NBA
    #1; if (a === 4'd11) begin fails++; $display("nba delay early"); end
    #2; if (a !== 4'd11) begin fails++; $display("nba delay late a=%0d", a); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

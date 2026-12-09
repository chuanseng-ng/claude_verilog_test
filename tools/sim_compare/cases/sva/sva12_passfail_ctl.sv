// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva12_passfail_ctl: $assertpassoff/passon/failoff/failon/vacuousoff (20.12)
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b10100011111010011110110000011100;
  bit [0:N-1] B = 32'b00010001011100000011100100001000;
  bit [0:N-1] C = 32'b00000001010010000100000000100000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int k1_f, k1_p, k2_f, k2_p;

  default clocking cb @(posedge clk); endclocking
  c1: assert property (a |-> ##1 b) k1_p++; else k1_f++;
  c2: assert property (a ##1 b) k2_p++; else k2_f++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;
      if (i == 6) $assertpassoff;
      if (i == 10) $assertpasson;
      if (i == 14) $assertfailoff;
      if (i == 18) $assertfailon;
      if (i == 22) $assertvacuousoff;
      if (i == 26) $assertnonvacuouson;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT k1_f=%0d", k1_f);
    $display("CNT k1_p=%0d", k1_p);
    $display("CNT k2_f=%0d", k2_f);
    $display("CNT k2_p=%0d", k2_p);
    $display("TEST PASS");
    $finish;
  end
endmodule

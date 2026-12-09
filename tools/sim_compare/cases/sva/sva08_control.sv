// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva08_control: default clocking/disable iff, $assertoff/$asserton/$assertkill/$assertpassoff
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
  int k1_f, k1_p, k2_f, k2_p, k3_c, k4_f, k4_p, k5_p;

  default clocking cb @(posedge clk); endclocking
  default disable iff (c);
  c1: assert property (a |-> ##1 b) k1_p++; else k1_f++;
  c2: assert property (a |-> b) k2_p++; else k2_f++;
  c3: cover property (a ##1 b) k3_c++;
  c4: assert property (@(posedge clk) disable iff (1'b0) a |-> ##2 b) k4_p++; else k4_f++;
  always @(posedge clk) assert (1'b1) k5_p++;    // immediate (procedural), control tasks apply

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;
      if (i == 6) $assertoff;
      if (i == 10) $asserton;
      if (i == 14) $assertoff(0, tb.c2);
      if (i == 17) $asserton(0, tb.c2);
      if (i == 20) $assertkill;
      if (i == 22) $asserton;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT k1_f=%0d", k1_f);
    $display("CNT k1_p=%0d", k1_p);
    $display("CNT k2_f=%0d", k2_f);
    $display("CNT k2_p=%0d", k2_p);
    $display("CNT k3_c=%0d", k3_c);
    $display("CNT k4_f=%0d", k4_f);
    $display("CNT k4_p=%0d", k4_p);
    $display("CNT k5_p=%0d", k5_p);
    $display("TEST PASS");
    $finish;
  end
endmodule

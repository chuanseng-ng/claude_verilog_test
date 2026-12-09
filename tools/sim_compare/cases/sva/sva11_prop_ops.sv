// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva11_prop_ops: property operators: nexttime/always/until/until_with/if-else/#-#/#=#/strong/weak
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b11010000010000100100000000000000;
  bit [0:N-1] B = 32'b00011101001110001100110100001001;
  bit [0:N-1] C = 32'b00000000101000101000000011010000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int q10_f, q10_p, q16_f, q16_p, q17_f, q17_p, q18_f, q18_p, q19_f, q19_p, q1_f, q1_p, q20_f, q20_p, q21_f, q21_p, q22_f, q22_p, q2_f, q2_p, q6_f, q6_p, q8_f, q8_p;

  q1: assert property (@(posedge clk) a |-> nexttime b) q1_p++; else q1_f++;
  q2: assert property (@(posedge clk) a |-> always b) q2_p++; else q2_f++;
  q6: assert property (@(posedge clk) a |-> (b until c)) q6_p++; else q6_f++;
  q8: assert property (@(posedge clk) a |-> (b until_with c)) q8_p++; else q8_f++;
  q10: assert property (@(posedge clk) if (c) (a |-> b) else (a |-> !b)) q10_p++; else q10_f++;
  q16: assert property (@(posedge clk) a #-# b) q16_p++; else q16_f++;
  q17: assert property (@(posedge clk) a #=# b) q17_p++; else q17_f++;
  q18: assert property (@(posedge clk) not (a ##1 b)) q18_p++; else q18_f++;
  q19: assert property (@(posedge clk) a iff b) q19_p++; else q19_f++;
  q20: assert property (@(posedge clk) a |-> strong(##[1:3] b)) q20_p++; else q20_f++;
  q21: assert property (@(posedge clk) a |-> weak(##[1:3] b)) q21_p++; else q21_f++;
  q22: assert property (@(posedge clk) a |-> ##[1:$] b) q22_p++; else q22_f++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT q10_f=%0d", q10_f);
    $display("CNT q10_p=%0d", q10_p);
    $display("CNT q16_f=%0d", q16_f);
    $display("CNT q16_p=%0d", q16_p);
    $display("CNT q17_f=%0d", q17_f);
    $display("CNT q17_p=%0d", q17_p);
    $display("CNT q18_f=%0d", q18_f);
    $display("CNT q18_p=%0d", q18_p);
    $display("CNT q19_f=%0d", q19_f);
    $display("CNT q19_p=%0d", q19_p);
    $display("CNT q1_f=%0d", q1_f);
    $display("CNT q1_p=%0d", q1_p);
    $display("CNT q20_f=%0d", q20_f);
    $display("CNT q20_p=%0d", q20_p);
    $display("CNT q21_f=%0d", q21_f);
    $display("CNT q21_p=%0d", q21_p);
    $display("CNT q22_f=%0d", q22_f);
    $display("CNT q22_p=%0d", q22_p);
    $display("CNT q2_f=%0d", q2_f);
    $display("CNT q2_p=%0d", q2_p);
    $display("CNT q6_f=%0d", q6_f);
    $display("CNT q6_p=%0d", q6_p);
    $display("CNT q8_f=%0d", q8_f);
    $display("CNT q8_p=%0d", q8_p);
    $display("TEST PASS");
    $finish;
  end
endmodule

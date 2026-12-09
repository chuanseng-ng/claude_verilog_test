// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva03_repetition: [*n], [*m:n], [->n], [=n], [*0]
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b10011000011101011100001111011010;
  bit [0:N-1] B = 32'b10100001010000011001111100011111;
  bit [0:N-1] C = 32'b11101000010011000110100001000000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int q1_c, q2_c, q3_c, q4_c, q5_c, q6_c, q7_c, q8_c, r1_f, r1_p, r2_f, r2_p, r3_f, r3_p, r4_f, r4_p, r5_f, r5_p, r6_f, r6_p;

  r1: assert property (@(posedge clk) a[*3] |-> b) r1_p++; else r1_f++;
  r2: assert property (@(posedge clk) a |-> b[*2]) r2_p++; else r2_f++;
  r3: assert property (@(posedge clk) a |-> ##1 b[*1:3] ##1 c) r3_p++; else r3_f++;
  r4: assert property (@(posedge clk) a |-> b[->2] ##1 c) r4_p++; else r4_f++;
  r5: assert property (@(posedge clk) a |-> b[=2] ##1 c) r5_p++; else r5_f++;
  r6: assert property (@(posedge clk) a |=> b[*0:2] ##1 c) r6_p++; else r6_f++;
  q1: cover sequence (@(posedge clk) a[*2:3]) q1_c++;
  q2: cover sequence (@(posedge clk) b[->2]) q2_c++;
  q3: cover sequence (@(posedge clk) b[=2]) q3_c++;
  q4: cover sequence (@(posedge clk) (a ##1 b)[*2]) q4_c++;
  q5: cover property (@(posedge clk) a[*2:3]) q5_c++;
  q6: cover property (@(posedge clk) b[->2]) q6_c++;
  q7: cover sequence (@(posedge clk) a ##1 b[*2] ##1 c) q7_c++;
  q8: cover sequence (@(posedge clk) a[=2] ##1 b) q8_c++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT q1_c=%0d", q1_c);
    $display("CNT q2_c=%0d", q2_c);
    $display("CNT q3_c=%0d", q3_c);
    $display("CNT q4_c=%0d", q4_c);
    $display("CNT q5_c=%0d", q5_c);
    $display("CNT q6_c=%0d", q6_c);
    $display("CNT q7_c=%0d", q7_c);
    $display("CNT q8_c=%0d", q8_c);
    $display("CNT r1_f=%0d", r1_f);
    $display("CNT r1_p=%0d", r1_p);
    $display("CNT r2_f=%0d", r2_f);
    $display("CNT r2_p=%0d", r2_p);
    $display("CNT r3_f=%0d", r3_f);
    $display("CNT r3_p=%0d", r3_p);
    $display("CNT r4_f=%0d", r4_f);
    $display("CNT r4_p=%0d", r4_p);
    $display("CNT r5_f=%0d", r5_f);
    $display("CNT r5_p=%0d", r5_p);
    $display("CNT r6_f=%0d", r6_f);
    $display("CNT r6_p=%0d", r6_p);
    $display("TEST PASS");
    $finish;
  end
endmodule

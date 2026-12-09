// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva02_delay: ##n, ##[m:n], |->, |=>, cover property vs cover sequence
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b00000010001110010000110111100000;
  bit [0:N-1] B = 32'b01000011010001100001010000110110;
  bit [0:N-1] C = 32'b00100000001000000011000000110000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int d1_f, d1_p, d2_f, d2_p, d3_f, d3_p, d4_f, d4_p, d5_f, d5_p, k1_c, k2_c, k3_c, k4_c, k5_c, k6_c;

  d1: assert property (@(posedge clk) a |-> ##2 b) d1_p++; else d1_f++;
  d2: assert property (@(posedge clk) a |-> ##[1:3] b) d2_p++; else d2_f++;
  d3: assert property (@(posedge clk) a |=> b) d3_p++; else d3_f++;
  d4: assert property (@(posedge clk) a ##1 b ##1 c) d4_p++; else d4_f++;
  d5: assert property (@(posedge clk) a |-> ##[0:2] b) d5_p++; else d5_f++;
  k1: cover property (@(posedge clk) a ##1 b) k1_c++;
  k2: cover property (@(posedge clk) a ##[1:3] b) k2_c++;
  k3: cover sequence (@(posedge clk) a ##[1:3] b) k3_c++;
  k4: cover sequence (@(posedge clk) a ##[0:2] b) k4_c++;
  k5: cover property (@(posedge clk) a ##2 b ##[1:2] c) k5_c++;
  k6: cover sequence (@(posedge clk) a ##2 b ##[1:2] c) k6_c++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT d1_f=%0d", d1_f);
    $display("CNT d1_p=%0d", d1_p);
    $display("CNT d2_f=%0d", d2_f);
    $display("CNT d2_p=%0d", d2_p);
    $display("CNT d3_f=%0d", d3_f);
    $display("CNT d3_p=%0d", d3_p);
    $display("CNT d4_f=%0d", d4_f);
    $display("CNT d4_p=%0d", d4_p);
    $display("CNT d5_f=%0d", d5_f);
    $display("CNT d5_p=%0d", d5_p);
    $display("CNT k1_c=%0d", k1_c);
    $display("CNT k2_c=%0d", k2_c);
    $display("CNT k3_c=%0d", k3_c);
    $display("CNT k4_c=%0d", k4_c);
    $display("CNT k5_c=%0d", k5_c);
    $display("CNT k6_c=%0d", k6_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

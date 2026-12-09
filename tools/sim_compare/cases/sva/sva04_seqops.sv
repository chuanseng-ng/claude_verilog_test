// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva04_seqops: and/or/intersect/throughout/within/first_match
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b11101110100101101101111011000011;
  bit [0:N-1] B = 32'b10111010110001011110000001001111;
  bit [0:N-1] C = 32'b00000001001010010110011110001001;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int o10_f, o10_p, o11_f, o11_p, o12_f, o12_p, o13_f, o13_p, o14_c, o15_c, o16_c, o1_c, o2_c, o3_c, o4_c, o5_c, o6_c, o7_c, o8_c, o9_c;

  o1: cover sequence (@(posedge clk) (a ##1 b) and (c ##[1:2] b)) o1_c++;
  o2: cover sequence (@(posedge clk) (a ##1 b) or (c ##1 b)) o2_c++;
  o3: cover sequence (@(posedge clk) (a ##[1:3] b) intersect (c ##[0:5] b)) o3_c++;
  o4: cover sequence (@(posedge clk) a throughout (b ##[1:3] c)) o4_c++;
  o5: cover sequence (@(posedge clk) (b ##1 c) within (a ##[1:5] a)) o5_c++;
  o6: cover sequence (@(posedge clk) first_match(a ##[1:3] b)) o6_c++;
  o7: cover sequence (@(posedge clk) a ##[1:3] b) o7_c++;
  o8: cover property (@(posedge clk) (a ##1 b) and (c ##[1:2] b)) o8_c++;
  o9: cover property (@(posedge clk) (a ##[1:3] b) intersect (c ##[0:5] b)) o9_c++;
  o10: assert property (@(posedge clk) a |-> ((b ##1 c) or (c ##1 b))) o10_p++; else o10_f++;
  o11: assert property (@(posedge clk) a |-> first_match(##[1:3] b) ##1 c) o11_p++; else o11_f++;
  o12: assert property (@(posedge clk) a |-> ##[1:3] b ##1 c) o12_p++; else o12_f++;
  o13: assert property (@(posedge clk) a |-> (b throughout (c[->1]))) o13_p++; else o13_f++;
  sequence sA; a ##1 b; endsequence
  sequence sB; c ##1 b; endsequence
  o14: cover sequence (@(posedge clk) sA and sB) o14_c++;
  o15: cover sequence (@(posedge clk) sA or sB) o15_c++;
  o16: cover sequence (@(posedge clk) sA intersect sB) o16_c++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT o10_f=%0d", o10_f);
    $display("CNT o10_p=%0d", o10_p);
    $display("CNT o11_f=%0d", o11_f);
    $display("CNT o11_p=%0d", o11_p);
    $display("CNT o12_f=%0d", o12_f);
    $display("CNT o12_p=%0d", o12_p);
    $display("CNT o13_f=%0d", o13_f);
    $display("CNT o13_p=%0d", o13_p);
    $display("CNT o14_c=%0d", o14_c);
    $display("CNT o15_c=%0d", o15_c);
    $display("CNT o16_c=%0d", o16_c);
    $display("CNT o1_c=%0d", o1_c);
    $display("CNT o2_c=%0d", o2_c);
    $display("CNT o3_c=%0d", o3_c);
    $display("CNT o4_c=%0d", o4_c);
    $display("CNT o5_c=%0d", o5_c);
    $display("CNT o6_c=%0d", o6_c);
    $display("CNT o7_c=%0d", o7_c);
    $display("CNT o8_c=%0d", o8_c);
    $display("CNT o9_c=%0d", o9_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

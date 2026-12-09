// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva06_implication: |-> |=> vacuity disable iff not implies iff
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b10101000000000000011001000001000;
  bit [0:N-1] B = 32'b00001000000000001110101010100011;
  bit [0:N-1] C = 32'b00000010000000001100010010101110;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int i1_f, i1_p, i2_f, i2_p, i3_f, i3_p, i4_f, i4_p, i5_f, i5_p, i6_f, i6_p, i8_f, i8_p, v1_c, v2_c, v3_c, v4_c, v5_c, v6_c;

  i1: assert property (@(posedge clk) a |-> b) i1_p++; else i1_f++;
  i2: assert property (@(posedge clk) a |=> b) i2_p++; else i2_f++;
  i3: assert property (@(posedge clk) a ##1 b |-> c) i3_p++; else i3_f++;
  i4: assert property (@(posedge clk) disable iff (c) a |-> ##1 b) i4_p++; else i4_f++;
  i5: assert property (@(posedge clk) disable iff (c) a ##1 b |=> c) i5_p++; else i5_f++;
  v1: cover property (@(posedge clk) a) v1_c++;
  v2: cover property (@(posedge clk) a ##0 b) v2_c++;
  v3: cover property (@(posedge clk) !a) v3_c++;
  v4: cover property (@(posedge clk) a ##1 b) v4_c++;
  v5: cover property (@(posedge clk) a |-> b) v5_c++;
  v6: cover property (@(posedge clk) a |=> b) v6_c++;
  i6: assert property (@(posedge clk) not (a ##1 b)) i6_p++; else i6_f++;
  i8: assert property (@(posedge clk) a iff b) i8_p++; else i8_f++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT i1_f=%0d", i1_f);
    $display("CNT i1_p=%0d", i1_p);
    $display("CNT i2_f=%0d", i2_f);
    $display("CNT i2_p=%0d", i2_p);
    $display("CNT i3_f=%0d", i3_f);
    $display("CNT i3_p=%0d", i3_p);
    $display("CNT i4_f=%0d", i4_f);
    $display("CNT i4_p=%0d", i4_p);
    $display("CNT i5_f=%0d", i5_f);
    $display("CNT i5_p=%0d", i5_p);
    $display("CNT i6_f=%0d", i6_f);
    $display("CNT i6_p=%0d", i6_p);
    $display("CNT i8_f=%0d", i8_f);
    $display("CNT i8_p=%0d", i8_p);
    $display("CNT v1_c=%0d", v1_c);
    $display("CNT v2_c=%0d", v2_c);
    $display("CNT v3_c=%0d", v3_c);
    $display("CNT v4_c=%0d", v4_c);
    $display("CNT v5_c=%0d", v5_c);
    $display("CNT v6_c=%0d", v6_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

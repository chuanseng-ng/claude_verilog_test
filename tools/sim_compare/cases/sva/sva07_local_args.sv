// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva07_local_args: local variables, sequence/property formal arguments, .triggered/.matched
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b00011000011000010101101000010101;
  bit [0:N-1] B = 32'b00100000001000100000000001100000;
  bit [0:N-1] C = 32'b00110000101111110000001000000000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int l11_c, l12_c, l1_f, l1_p, l2_f, l2_p, l3_f, l3_p, l4_f, l4_p, l5_c, l6_c, l7_f, l7_p, l8_f, l8_p, l9_f, l9_p;

  sequence sq(x, y);
    x ##1 y;
  endsequence
  sequence sd(logic x, int n, logic y);
    x ##n y;
  endsequence
  property pr(logic p, logic q, int n);
    p |-> ##n q;
  endproperty
  l1: assert property (@(posedge clk) pr(a, b, 2)) l1_p++; else l1_f++;
  l2: assert property (@(posedge clk) pr(a, b, 1)) l2_p++; else l2_f++;
  l3: assert property (@(posedge clk) sq(a, b) |-> c) l3_p++; else l3_f++;
  l4: assert property (@(posedge clk) sd(a, 2, b) |-> c) l4_p++; else l4_f++;
  l5: cover sequence (@(posedge clk) sq(a, b)) l5_c++;
  l6: cover sequence (@(posedge clk) sd(a, 2, b)) l6_c++;
  property pl1; int v; (a, v = cnt) |-> ##3 (cnt == v + 3); endproperty
  property pl2; int v; (a, v = cnt) |-> ##3 (cnt == v + 4); endproperty
  property pl3; logic [1:0] v; (a, v = {b, c}) |-> ##1 ({b, c} != v); endproperty
  property pl4; logic [1:0] v; (a, v = {b, c}) ##2 ({b, c} == v) |-> 1; endproperty
  l7: assert property (@(posedge clk) pl1) l7_p++; else l7_f++;
  l8: assert property (@(posedge clk) pl2) l8_p++; else l8_f++;
  l9: assert property (@(posedge clk) pl3) l9_p++; else l9_f++;
  sequence sloc; int v; (a, v = cnt) ##2 (cnt == v + 2); endsequence
  l11: cover sequence (@(posedge clk) sloc) l11_c++;
  sequence sab; a ##1 b; endsequence
  always @(posedge clk) if (sab.triggered) l12_c++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT l11_c=%0d", l11_c);
    $display("CNT l12_c=%0d", l12_c);
    $display("CNT l1_f=%0d", l1_f);
    $display("CNT l1_p=%0d", l1_p);
    $display("CNT l2_f=%0d", l2_f);
    $display("CNT l2_p=%0d", l2_p);
    $display("CNT l3_f=%0d", l3_f);
    $display("CNT l3_p=%0d", l3_p);
    $display("CNT l4_f=%0d", l4_f);
    $display("CNT l4_p=%0d", l4_p);
    $display("CNT l5_c=%0d", l5_c);
    $display("CNT l6_c=%0d", l6_c);
    $display("CNT l7_f=%0d", l7_f);
    $display("CNT l7_p=%0d", l7_p);
    $display("CNT l8_f=%0d", l8_f);
    $display("CNT l8_p=%0d", l8_p);
    $display("CNT l9_f=%0d", l9_f);
    $display("CNT l9_p=%0d", l9_p);
    $display("TEST PASS");
    $finish;
  end
endmodule

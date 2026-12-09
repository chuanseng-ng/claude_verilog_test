// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva10_expect_assume: expect statement, assume property, action-block forms
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b00000100001011101000010010100000;
  bit [0:N-1] B = 32'b01111110011100010000111000010011;
  bit [0:N-1] C = 32'b11000010111101001000001000100011;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int e1_f, e1_p, e2_f, e2_p, m1_f, m1_p, r1_f, r1_p, r2_f;

  initial begin
    for (int k = 0; k < 6; k++) begin
      repeat (3) @(posedge clk);
      expect (@(posedge clk) a ##[1:3] b) e1_p++; else e1_f++;
    end
  end
  initial begin
    @(posedge clk);
    repeat (5) begin
      @(posedge clk);
      expect (@(posedge clk) c ##1 b) e2_p++; else e2_f++;
    end
  end
  m1: assume property (@(posedge clk) a |-> ##1 !a) m1_p++; else m1_f++;
  r1: assert property (@(posedge clk) b |-> ##[1:2] c) begin r1_p++; end else begin r1_f++; end
  w1: assert property (@(posedge clk) b ##1 c) else r2_f++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT e1_f=%0d", e1_f);
    $display("CNT e1_p=%0d", e1_p);
    $display("CNT e2_f=%0d", e2_f);
    $display("CNT e2_p=%0d", e2_p);
    $display("CNT m1_f=%0d", m1_f);
    $display("CNT m1_p=%0d", m1_p);
    $display("CNT r1_f=%0d", r1_f);
    $display("CNT r1_p=%0d", r1_p);
    $display("CNT r2_f=%0d", r2_f);
    $display("TEST PASS");
    $finish;
  end
endmodule

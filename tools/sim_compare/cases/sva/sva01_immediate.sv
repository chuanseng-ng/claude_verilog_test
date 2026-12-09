// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva01_immediate: immediate assert/assume/cover and action blocks
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b00000000000000000000000000000000;
  bit [0:N-1] B = 32'b00000000000000000000000000000000;
  bit [0:N-1] C = 32'b00000000000000000000000000000000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int m_f, m_p, s_f, s_p, t_p, u_f, v_c;

  int x;
  initial begin
    for (x = 0; x < 8; x++) begin
      assert (x % 2 == 0) s_p++; else s_f++;
      assume (x < 6) m_p++; else m_f++;
      cover (x >= 5) v_c++;
      assert (x == 3) t_p++;            // pass action only
      assert (x != 3) u_f++;
      #1;
    end
  end

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT m_f=%0d", m_f);
    $display("CNT m_p=%0d", m_p);
    $display("CNT s_f=%0d", s_f);
    $display("CNT s_p=%0d", s_p);
    $display("CNT t_p=%0d", t_p);
    $display("CNT u_f=%0d", u_f);
    $display("CNT v_c=%0d", v_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

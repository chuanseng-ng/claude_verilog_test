// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva05_sampled: $rose/$fell/$stable/$changed/$past(+n,+gate), $onehot, $countones
module tb;
  localparam int N = 32;
  bit clk = 0;
  always #5 clk = ~clk;
  bit a, b, c;
  bit [0:N-1] A = 32'b01100000000000110100101001001010;
  bit [0:N-1] B = 32'b01010110000110010010101110000000;
  bit [0:N-1] C = 32'b00000100111010100000011000011000;
  int cyc;
  int cnt;
  always @(posedge clk) cnt <= cnt + 1;
  int s10_c, s11_c, s12_c, s13_c, s14_c, s15_c, s16_c, s17_c, s1_f, s1_p, s2_f, s2_p, s3_f, s3_p, s4_f, s4_p, s5_f, s5_p, s6_f, s6_p, s7_f, s7_p, s8_f, s8_p, s9_c;

  s1: assert property (@(posedge clk) $rose(a) |-> b) s1_p++; else s1_f++;
  s2: assert property (@(posedge clk) $fell(a) |-> !b) s2_p++; else s2_f++;
  s3: assert property (@(posedge clk) $stable(a) |-> $stable(b)) s3_p++; else s3_f++;
  s4: assert property (@(posedge clk) $changed(b) |-> a) s4_p++; else s4_f++;
  s5: assert property (@(posedge clk) b |-> $past(a)) s5_p++; else s5_f++;
  s6: assert property (@(posedge clk) c |-> $past(a, 2)) s6_p++; else s6_f++;
  s7: assert property (@(posedge clk) b |-> $past(a, 1, c)) s7_p++; else s7_f++;
  s8: assert property (@(posedge clk) c |-> $past(b, 3) == a) s8_p++; else s8_f++;
  s9: cover property (@(posedge clk) $rose(a)) s9_c++;
  s10: cover property (@(posedge clk) $fell(a)) s10_c++;
  s11: cover property (@(posedge clk) $stable(a)) s11_c++;
  s12: cover property (@(posedge clk) $changed(b)) s12_c++;
  s13: cover property (@(posedge clk) $rose(a) && $past(c)) s13_c++;
  s14: cover property (@(posedge clk) $onehot({a,b,c})) s14_c++;
  s15: cover property (@(posedge clk) $countones({a,b,c}) == 2) s15_c++;
  s16: cover property (@(posedge clk) $isunknown(a)) s16_c++;
  s17: cover property (@(posedge clk) $onehot0({a,b,c})) s17_c++;

  initial begin
    for (int i = 0; i < N; i++) begin
      a = A[i]; b = B[i]; c = C[i]; cyc = i;

      @(posedge clk); #1;
    end
    a = 0; b = 0; c = 0;
    repeat (10) @(posedge clk);
    #1;
    $display("CNT s10_c=%0d", s10_c);
    $display("CNT s11_c=%0d", s11_c);
    $display("CNT s12_c=%0d", s12_c);
    $display("CNT s13_c=%0d", s13_c);
    $display("CNT s14_c=%0d", s14_c);
    $display("CNT s15_c=%0d", s15_c);
    $display("CNT s16_c=%0d", s16_c);
    $display("CNT s17_c=%0d", s17_c);
    $display("CNT s1_f=%0d", s1_f);
    $display("CNT s1_p=%0d", s1_p);
    $display("CNT s2_f=%0d", s2_f);
    $display("CNT s2_p=%0d", s2_p);
    $display("CNT s3_f=%0d", s3_f);
    $display("CNT s3_p=%0d", s3_p);
    $display("CNT s4_f=%0d", s4_f);
    $display("CNT s4_p=%0d", s4_p);
    $display("CNT s5_f=%0d", s5_f);
    $display("CNT s5_p=%0d", s5_p);
    $display("CNT s6_f=%0d", s6_f);
    $display("CNT s6_p=%0d", s6_p);
    $display("CNT s7_f=%0d", s7_f);
    $display("CNT s7_p=%0d", s7_p);
    $display("CNT s8_f=%0d", s8_f);
    $display("CNT s8_p=%0d", s8_p);
    $display("CNT s9_c=%0d", s9_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

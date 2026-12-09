// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva09_deferred: assert #0 / assert final / cover #0 glitch filtering (IEEE 1800-2017 16.4)
module tb;
  int simp_p, simp_f, d0_p, d0_f, cov_c;
  int x, y;
  function void i_d0p(); d0_p++; endfunction
  function void i_d0f(); d0_f++; endfunction
  function void i_cv(); cov_c++; endfunction
  // glitch: y follows x through a nonblocking assignment, so x != y inside the Active region
  always @(x) y <= x;
  always @(x or y) assert (x == y) simp_p++; else simp_f++;
  always @(x or y) assert #0 (x == y) i_d0p(); else i_d0f();
  always @(x or y) cover #0 (x == y) i_cv();
  initial begin
    x = 0;
    #1 x = 1;
    #1 x = 0;
    #1 x = 1;
    #5;
    $display("CNT simp_p=%0d", simp_p); $display("CNT simp_f=%0d", simp_f);
    $display("CNT d0_p=%0d", d0_p);     $display("CNT d0_f=%0d", d0_f);
    $display("CNT cov_c=%0d", cov_c);
    $display("TEST PASS");
    $finish;
  end
endmodule

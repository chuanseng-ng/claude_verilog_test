// SIMCASE top=tb timeout=60
// $sformatf / $sformat / $psprintf-free formatting: %d %0d %h %0h %b %o %s %c %t-free %e/%f/%g width/precision, %% , negative, 4-state x/z, strings, %p-free.
module tb;
  int fails = 0;
  string s;
  bit [15:0] v = 16'hBEEF;
  logic [7:0] x = 8'b1010_xz01;
  int n = -42;
  real r = 3.14159;
  task automatic chk(string got, string exp);
    if (got != exp) begin fails++; $display("got [%s] exp [%s]", got, exp); end
  endtask
  initial begin
    chk($sformatf("%d", 5), "          5");
    chk($sformatf("%0d", 5), "5");
    chk($sformatf("%5d|", 5), "    5|");
    chk($sformatf("%-5d|", 5), "5    |");
    chk($sformatf("%05d", 5), "00005");
    chk($sformatf("%0d", n), "-42");
    chk($sformatf("%h", v), "beef");
    chk($sformatf("%H", v), "beef");
    chk($sformatf("%0h", 8'h0A), "a");
    chk($sformatf("%h", 8'h0A), "0a");
    chk($sformatf("%b", 4'b1010), "1010");
    chk($sformatf("%0b", 8'b0000_0101), "101");
    chk($sformatf("%o", 9'o777), "777");
    chk($sformatf("%b", x), "1010xz01");
    chk($sformatf("%h", 8'b1010_xxxx), "ax");
    chk($sformatf("%h", 8'bzzzz_0101), "z5");
    chk($sformatf("%h", 8'b1x10_0101), "X5");
    chk($sformatf("%s", "abc"), "abc");
    chk($sformatf("%5s|", "ab"), "   ab|");
    chk($sformatf("%-5s|", "ab"), "ab   |");
    chk($sformatf("%c", 8'h41), "A");
    chk($sformatf("%%"), "%");
    chk($sformatf("%0d%%", 50), "50%");
    chk($sformatf("%f", r), "3.141590");
    chk($sformatf("%.2f", r), "3.14");
    chk($sformatf("%8.3f|", r), "   3.142|");
    chk($sformatf("%e", 1234.5), "1.234500e+03");
    chk($sformatf("%g", 100000.0), "100000");
    chk($sformatf("%d %d", 1, 2), "          1           2");
    chk($sformatf("%0d,%0d,%0d", 1, 2, 3), "1,2,3");
    chk($sformatf("%x", 8'hFF), "ff");
    s = "pre"; $sformat(s, "%s-%0d", s, 7);
    chk(s, "pre-7");
    chk($sformatf("%0d", 64'hFFFF_FFFF_FFFF_FFFF), "18446744073709551615");
    chk($sformatf("%0d", $signed(8'hFF)), "-1");
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

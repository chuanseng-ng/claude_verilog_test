// SIMCASE top=tb expect=pass
// Tests SV string built-in methods (IEEE 1800 §6.16)
module tb;
  int fail = 0;
  string s, s2, s3, s4, s5;
  real   r;

  task automatic chk_i(string name, int got, int expected);
    if (got !== expected) begin
      $display("TEST FAIL: %s: got %0d expected %0d", name, got, expected);
      fail++;
    end
  endtask

  task automatic chk_s(string name, string got, string expected);
    if (got != expected) begin
      $display("TEST FAIL: %s: got '%s' expected '%s'", name, got, expected);
      fail++;
    end
  endtask

  initial begin
    s  = "Hello World";
    s2 = "hello world";
    s3 = "42";
    s4 = "3.14";
    s5 = "";

    // .len()
    chk_i("len Hello World", s.len(), 11);
    chk_i("len empty",       s5.len(), 0);

    // .toupper() / .tolower()
    chk_s("toupper", s.toupper(), "HELLO WORLD");
    chk_s("tolower", s.tolower(), "hello world");

    // .substr(start, end) — end is inclusive
    chk_s("substr 0,4",  s.substr(0, 4),  "Hello");
    chk_s("substr 6,10", s.substr(6, 10), "World");

    // .compare() — 0 if equal, <0 if less, >0 if greater
    chk_i("compare equal", s.compare(s),    0);
    chk_i("compare lt",    (s.compare("ZZZ") < 0) ? 1 : 0, 1);
    chk_i("compare gt",    (s.compare("AAA") > 0) ? 1 : 0, 1);

    // .icompare() — case-insensitive
    chk_i("icompare equal", s.icompare(s2), 0);
    chk_i("icompare ne",    (s.icompare("XYZ") != 0) ? 1 : 0, 1);

    // .getc() / .putc()
    chk_i("getc 0", s.getc(0), "H");
    s.putc(0, "h");
    chk_s("putc 0 h", s, "hello World");
    s.putc(0, "H"); // restore

    // .atoi() — string to integer
    chk_i("atoi 42", s3.atoi(), 42);

    // .atoreal() — string to real
    r = s4.atoreal();
    if (r < 3.13 || r > 3.15) begin
      $display("TEST FAIL: atoreal: got %f expected ~3.14", r);
      fail++;
    end

    // Numeric-to-string conversions
    s5 = ""; s5.itoa(255);    chk_s("itoa 255",  s5, "255");
    s5 = ""; s5.hextoa(255);  chk_s("hextoa 255", s5, "ff");
    s5 = ""; s5.octtoa(8);    chk_s("octtoa 8",   s5, "10");
    s5 = ""; s5.bintoa(5);    chk_s("bintoa 5",   s5, "101");
    s5 = ""; s5.realtoa(1.5); chk_s("realtoa 1.5",s5, "1.5");

    // String-to-number (string as base-2/8/16 encoding)
    s5 = "ff";  chk_i("atohex ff",  s5.atohex(), 255);
    s5 = "10";  chk_i("atooct 10",  s5.atooct(),   8);
    s5 = "101"; chk_i("atobin 101", s5.atobin(),   5);

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

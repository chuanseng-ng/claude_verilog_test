// SIMCASE top=tb timeout=60
// string methods: len, getc/putc, toupper/tolower, compare/icompare, substr, atoi/atohex/atobin/atoreal, itoa/hextoa, concat/replication, comparison operators, index.
module tb;
  int fails = 0;
  string s, t, u;
  initial begin
    s = "Hello, World";
    if (s.len() != 12) begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.getc(0) != "H") begin fails++; $display("chk line %0d", `__LINE__); end
    t = s; t.putc(0, "J"); if (t != "Jello, World" || s != "Hello, World") begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.toupper() != "HELLO, WORLD" || s.tolower() != "hello, world") begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.substr(7, 11) != "World") begin fails++; $display("substr=%s", s.substr(7, 11)); end
    if (s.compare("Hello, World") != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.compare("Hello, Xorld") >= 0) begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.icompare("HELLO, WORLD") != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.compare("Hello") <= 0) begin fails++; $display("chk line %0d", `__LINE__); end
    if ("abc" >= "abd") begin fails++; $display("chk line %0d", `__LINE__); end
    if (!("b" > "a")) begin fails++; $display("chk line %0d", `__LINE__); end
    if ("abc" != "abc") begin fails++; $display("chk line %0d", `__LINE__); end
    u = "123"; if (u.atoi() != 123) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "ff"; if (u.atohex() != 255) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "101"; if (u.atobin() != 5) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "17"; if (u.atooct() != 15) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "3.5"; if (u.atoreal() != 3.5) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "-42"; if (u.atoi() != -42) begin fails++; $display("chk line %0d", `__LINE__); end
    u = "12abc"; if (u.atoi() != 12) begin fails++; $display("atoi trailing=%0d", u.atoi()); end
    t = ""; t.itoa(987); if (t != "987") begin fails++; $display("chk line %0d", `__LINE__); end
    t = ""; t.hextoa(255); if (t != "ff") begin fails++; $display("hextoa=%s", t); end
    t = ""; t.bintoa(5); if (t != "101") begin fails++; $display("chk line %0d", `__LINE__); end
    t = ""; t.octtoa(8); if (t != "10") begin fails++; $display("chk line %0d", `__LINE__); end
    t = {s, "!", "x"}; if (t != "Hello, World!x") begin fails++; $display("chk line %0d", `__LINE__); end
    t = {3{"ab"}}; if (t != "ababab") begin fails++; $display("chk line %0d", `__LINE__); end
    if ({"a", "b"} != "ab") begin fails++; $display("chk line %0d", `__LINE__); end
    t = "";
    if (t.len() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    t = "a\tb"; if (t.len() != 3) begin fails++; $display("chk line %0d", `__LINE__); end
    t = "x"; t = {t, t}; if (t != "xx") begin fails++; $display("chk line %0d", `__LINE__); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

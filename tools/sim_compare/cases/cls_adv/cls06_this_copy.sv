// SIMCASE top=tb expect=pass
// 'this' reference in class methods and manual copy constructor
class Point;
  int x, y;
  function new(int x_, int y_);
    this.x = x_;
    this.y = y_;
  endfunction
  function Point clone();
    automatic Point c = new(this.x, this.y);
    clone = c;
  endfunction
  function bit equals(Point other);
    equals = (this.x == other.x) && (this.y == other.y);
  endfunction
  function void translate(int dx, int dy);
    this.x += dx;
    this.y += dy;
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic Point p1 = new(3, 7);
    automatic Point p2 = p1.clone();

    // Clone should be a different object with same values
    if (p1.x !== 3 || p1.y !== 7) begin
      $display("TEST FAIL: p1 expected (3,7)"); fails++;
    end
    if (!p1.equals(p2)) begin
      $display("TEST FAIL: p1.equals(p2) should be true"); fails++;
    end

    // Modifying p2 should not affect p1
    p2.translate(10, 20);
    if (p1.x !== 3 || p1.y !== 7) begin
      $display("TEST FAIL: p1 should be unaffected after p2.translate"); fails++;
    end
    if (p2.x !== 13 || p2.y !== 27) begin
      $display("TEST FAIL: p2 expected (13,27), got (%0d,%0d)", p2.x, p2.y); fails++;
    end
    if (p1.equals(p2)) begin
      $display("TEST FAIL: p1.equals(p2) should be false after translate"); fails++;
    end

    // 'this' in translate chain
    p1.translate(0, 0);  // no-op
    if (p1.x !== 3 || p1.y !== 7) begin
      $display("TEST FAIL: p1 should not change after zero translate"); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Tests $clog2, $countones, $onehot, $onehot0, $isunknown, $signed, $unsigned
module tb;
  int fail = 0;

  task automatic chk(string name, int got, int expected);
    if (got !== expected) begin
      $display("TEST FAIL: %s: got %0d expected %0d", name, got, expected);
      fail++;
    end
  endtask

  logic [7:0] v1 = 8'b1011_0100; // 4 ones
  logic [7:0] one_hot = 8'b0000_0100;
  logic [7:0] multi = 8'b0000_0110;
  logic [7:0] zero = 8'b0000_0000;
  logic [1:0] xz = 2'bxz; // only used for $isunknown

  initial begin
    chk("clog2(0)",   $clog2(0),   0);
    chk("clog2(1)",   $clog2(1),   0);
    chk("clog2(2)",   $clog2(2),   1);
    chk("clog2(4)",   $clog2(4),   2);
    chk("clog2(8)",   $clog2(8),   3);
    chk("clog2(9)",   $clog2(9),   4);
    chk("clog2(16)",  $clog2(16),  4);

    chk("countones(10110100)", $countones(v1), 4);
    chk("onehot(00000100)",    $onehot(one_hot), 1);
    chk("onehot(00000110)",    $onehot(multi),   0);
    chk("onehot0(0)",          $onehot0(zero),   1);
    chk("onehot0(one_hot)",    $onehot0(one_hot),1);
    chk("onehot0(multi)",      $onehot0(multi),  0);

    // $isunknown: 1 if any bit is x/z
    chk("isunknown(xz)",       $isunknown(xz),   1);
    chk("isunknown(v1)",       $isunknown(v1),   0);

    // $signed/$unsigned: check sign-extension behavior
    begin
      logic [3:0] neg4 = 4'b1100; // -4 as signed
      int s, u;
      s = $signed(neg4);   // should sign-extend to -4
      u = $unsigned(neg4); // should zero-extend to 12
      chk("signed(-4)", s, -4);
      chk("unsigned(12)", u, 12);
    end

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

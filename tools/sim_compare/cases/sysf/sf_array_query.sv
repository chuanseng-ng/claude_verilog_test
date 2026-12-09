// SIMCASE top=tb expect=pass
// Tests $bits, $size, $dimensions, $unpacked_dimensions, $high, $low, $left, $right, $increment
module tb;
  typedef logic [7:0] byte_t;

  logic [31:0] packed_vec = '0;
  logic [3:0][7:0] packed_2d = '0;
  logic [7:0] unp[0:3];
  logic [7:0] unp2[0:1][0:3];

  typedef struct packed { logic [15:0] a; logic [7:0] b; } s_t;
  s_t st = '0;

  int fail = 0;

  task automatic chk(string name, int got, int expected);
    if (got !== expected) begin
      $display("TEST FAIL: %s: got %0d expected %0d", name, got, expected);
      fail++;
    end
  endtask

  initial begin
    foreach (unp[i])  unp[i]  = '0;
    foreach (unp2[i,j]) unp2[i][j] = '0;

    // packed_vec: logic[31:0] — left=31, right=0, descending
    chk("bits(packed_vec)",          $bits(packed_vec),           32);
    chk("size(packed_vec)",          $size(packed_vec),           32);
    chk("dimensions(packed_vec)",    $dimensions(packed_vec),      1);
    chk("high(packed_vec)",          $high(packed_vec),           31);
    chk("low(packed_vec)",           $low(packed_vec),             0);
    chk("left(packed_vec)",          $left(packed_vec),           31);
    chk("right(packed_vec)",         $right(packed_vec),           0);
    chk("increment(packed_vec)",     $increment(packed_vec),       1); // [31:0]: left>right → 1 per LRM §20.7

    // packed_2d: logic[3:0][7:0] — outer [3:0] descending
    chk("bits(packed_2d)",           $bits(packed_2d),            32);
    chk("size(packed_2d)",           $size(packed_2d),             4);
    chk("dimensions(packed_2d)",     $dimensions(packed_2d),       2);
    chk("high(packed_2d)",           $high(packed_2d),             3);
    chk("low(packed_2d)",            $low(packed_2d),              0);

    // unp: logic[7:0] [0:3] — unpacked [0:3] ascending
    chk("bits(unp)",                 $bits(unp),                  32);
    chk("size(unp)",                 $size(unp),                   4);
    chk("dimensions(unp)",           $dimensions(unp),             2);
    chk("unpacked_dim(unp)",         $unpacked_dimensions(unp),    1);
    chk("high(unp)",                 $high(unp),                   3);
    chk("low(unp)",                  $low(unp),                    0);
    chk("left(unp)",                 $left(unp),                   0);
    chk("right(unp)",                $right(unp),                  3);
    chk("increment(unp)",            $increment(unp),             -1); // [0:3]: left<right → -1 per LRM §20.7

    // unp2: logic[7:0] [0:1][0:3]
    chk("dimensions(unp2)",          $dimensions(unp2),            3);
    chk("unpacked_dim(unp2)",        $unpacked_dimensions(unp2),   2);

    // struct: s_t has 24 bits
    chk("bits(st)",                  $bits(st),                   24);
    chk("bits(byte_t)",              $bits(byte_t),                8);

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

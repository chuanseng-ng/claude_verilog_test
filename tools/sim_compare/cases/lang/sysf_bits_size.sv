// SIMCASE top=tb expect=pass
// $bits, $size, $dimensions, $left, $right for packed and unpacked arrays
typedef struct packed {
  logic [15:0] addr;
  logic [7:0]  data;
  logic        valid;
} Pkt;

module tb;
  int fails = 0;
  initial begin
    // $bits for packed types
    if ($bits(Pkt) !== 25) begin
      $display("TEST FAIL: $bits(Pkt) expected 25, got %0d", $bits(Pkt)); fails++;
    end
    if ($bits(logic [7:0]) !== 8) begin
      $display("TEST FAIL: $bits(logic[7:0]) expected 8, got %0d", $bits(logic [7:0])); fails++;
    end

    // $size for array
    begin
      automatic int arr [4] = '{0, 0, 0, 0};
      if ($size(arr) !== 4) begin
        $display("TEST FAIL: $size(int[4]) expected 4, got %0d", $size(arr)); fails++;
      end
    end

    // $dimensions: for int arr[3][4], int has 1 packed dim, plus 2 unpacked = 3 total
    begin
      automatic int arr2 [3][4] = '{'{ 0,0,0,0}, '{0,0,0,0}, '{0,0,0,0}};
      if ($dimensions(arr2) !== 3) begin
        $display("TEST FAIL: $dimensions(int[3][4]) expected 3, got %0d", $dimensions(arr2)); fails++;
      end
    end

    // $left, $right for packed vector
    begin
      automatic logic [7:1] vec = '0;
      if ($left(vec) !== 7) begin
        $display("TEST FAIL: $left(logic[7:1]) expected 7, got %0d", $left(vec)); fails++;
      end
      if ($right(vec) !== 1) begin
        $display("TEST FAIL: $right(logic[7:1]) expected 1, got %0d", $right(vec)); fails++;
      end
    end

    // $high, $low
    begin
      automatic logic [3:0] v = '0;
      if ($high(v) !== 3) begin
        $display("TEST FAIL: $high(logic[3:0]) expected 3, got %0d", $high(v)); fails++;
      end
      if ($low(v) !== 0) begin
        $display("TEST FAIL: $low(logic[3:0]) expected 0, got %0d", $low(v)); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

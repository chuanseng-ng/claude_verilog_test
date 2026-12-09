// SIMCASE top=tb expect=pass
// let declaration — a parameterized inline expression alias
let is_onehot(v) = $onehot(v);
let max_of(a, b) = (a > b) ? a : b;

module tb;
  initial begin
    logic [7:0] v;
    int x, y, m;
    v = 8'b0001_0000;
    x = 15; y = 23;
    m = max_of(x, y);
    if (is_onehot(v) && m === 23)
      $display("TEST PASS");
    else
      $display("TEST FAIL: onehot=%0b max=%0d", is_onehot(v), m);
    $finish;
  end
endmodule

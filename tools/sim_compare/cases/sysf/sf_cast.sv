// SIMCASE top=tb expect=pass
// Tests $cast (dynamic), $signed/$unsigned, $itor/$rtoi, $realtobits/$bitstoreal
module tb;
  class base_c;
    int kind = 0;
  endclass

  class derived_c extends base_c;
    int extra = 99;
    function new(); kind = 1; endfunction
  endclass

  int fail = 0;

  task automatic chk_i(string name, int got, int expected);
    if (got !== expected) begin
      $display("TEST FAIL: %s: got %0d expected %0d", name, got, expected);
      fail++;
    end
  endtask

  task automatic chk_r(string name, real got, real expected);
    if (got != expected) begin
      $display("TEST FAIL: %s: got %f expected %f", name, got, expected);
      fail++;
    end
  endtask

  base_c    b;
  derived_c d;
  derived_c d2;
  int rc;

  initial begin
    d = new();

    // Upcast: derived handle stored in base variable
    b = d; // implicit upcast always succeeds
    chk_i("upcast kind", b.kind, 1);

    // Downcast success: b actually holds a derived_c
    rc = $cast(d2, b);
    chk_i("$cast success return", rc, 1);
    chk_i("$cast success extra", d2.extra, 99);

    // Downcast fail: b holds a base_c, cast to derived fails.
    // Per IEEE 1800 §8.16: on failure the target is NOT modified (unchanged from last successful cast).
    b = new();
    rc = $cast(d2, b);
    chk_i("$cast fail return",        rc, 0);
    chk_i("$cast fail d2 unchanged",  d2.extra, 99); // d2 retains value from successful cast above

    // $signed/$unsigned
    begin
      logic [3:0] neg4 = 4'b1100;
      int s_val, u_val;
      s_val = $signed(neg4);
      u_val = $unsigned(neg4);
      chk_i("$signed 4b1100",   s_val, -4);
      chk_i("$unsigned 4b1100", u_val, 12);
    end

    // $itor / $rtoi
    chk_r("$itor(42)",   $itor(42),  42.0);
    chk_i("$rtoi(3.9)",  $rtoi(3.9), 3);    // truncates toward zero

    // $realtobits / $bitstoreal
    begin
      real orig = 1.5;
      longint bits;
      real back;
      bits = $realtobits(orig);
      back = $bitstoreal(bits);
      if (back != orig) begin
        $display("TEST FAIL: realtobits round-trip: got %f expected %f", back, orig);
        fail++;
      end
    end

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

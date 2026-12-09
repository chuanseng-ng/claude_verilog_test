// SIMCASE top=tb expect=pass
// Multi-dimensional arrays: packed, unpacked, 2D/3D access and slicing
module tb;
  int fails = 0;
  initial begin
    // 2D unpacked array
    begin
      automatic int m[3][4];
      for (int i = 0; i < 3; i++) begin
        for (int j = 0; j < 4; j++) begin
          m[i][j] = i * 4 + j;
        end
      end
      if (m[1][2] !== 6) begin
        $display("TEST FAIL: m[1][2] expected 6, got %0d", m[1][2]); fails++;
      end
      // Row slice
      begin
        automatic int row[] = m[2];  // entire row 2
        if (row[3] !== 11) begin
          $display("TEST FAIL: m[2][3] expected 11, got %0d", row[3]); fails++;
        end
      end
    end

    // 2D packed array
    begin
      automatic logic [3:0][7:0] packed2d = '0;  // 4 bytes packed
      packed2d[2] = 8'hCA;
      if (packed2d[2] !== 8'hCA) begin
        $display("TEST FAIL: packed2d[2] expected 0xCA, got %02h", packed2d[2]); fails++;
      end
      // Bit slice within packed
      if (packed2d[2][7:4] !== 4'hC) begin
        $display("TEST FAIL: packed2d[2][7:4] expected 0xC, got %01h", packed2d[2][7:4]); fails++;
      end
    end

    // Dynamic array of dynamic arrays (jagged)
    begin
      automatic int rows[][];
      rows = new[3];
      for (int i = 0; i < 3; i++) begin
        rows[i] = new[i + 1];
        for (int j = 0; j <= i; j++) begin
          rows[i][j] = i + j;
        end
      end
      if (rows[2][1] !== 3) begin
        $display("TEST FAIL: rows[2][1] expected 3, got %0d", rows[2][1]); fails++;
      end
      if (rows[0].size() !== 1) begin
        $display("TEST FAIL: rows[0].size() expected 1, got %0d", rows[0].size()); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

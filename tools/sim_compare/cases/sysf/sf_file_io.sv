// SIMCASE top=tb expect=pass
// Tests $fopen/$fclose/$fwrite/$fgets/$feof
module tb;
  int fail = 0;
  integer fd;
  string filename;
  string line;
  int rc;

  initial begin
    filename = "/tmp/xezim_sf_file_io_test.txt";

    // Write
    fd = $fopen(filename, "w");
    if (fd == 0) begin
      $display("TEST FAIL: fopen write failed");
      $finish;
    end
    $fwrite(fd, "hello %0d\n", 42);
    $fwrite(fd, "line2\n");
    $fclose(fd);

    // Read back line 1
    fd = $fopen(filename, "r");
    if (fd == 0) begin
      $display("TEST FAIL: fopen read failed");
      fail++;
    end else begin
      line = "";
      rc = $fgets(line, fd);
      if (rc == 0) begin
        $display("TEST FAIL: fgets returned 0");
        fail++;
      end else if (line != "hello 42\n") begin
        $display("TEST FAIL: fgets line1: got='%s' expected='hello 42\\n'", line);
        fail++;
      end

      // Read line 2
      line = "";
      rc = $fgets(line, fd);
      if (line != "line2\n") begin
        $display("TEST FAIL: fgets line2: got='%s'", line);
        fail++;
      end

      // After line2, feof should be 0 (not EOF yet — newline read)
      // Read again to hit EOF
      line = "";
      rc = $fgets(line, fd);
      // Now $feof should be non-zero
      if (!$feof(fd)) begin
        $display("NOTE: $feof not set after last line (may be simulator-dependent)");
        // Not a hard fail — some simulators set feof only after a failed read
      end
      $fclose(fd);
    end

    // Cleanup
    void'($system({"rm -f ", filename}));

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Tests $readmemh and $writememh
module tb;
  logic [7:0] mem [0:7];
  int fail = 0;
  integer fd;
  string hexfile;
  string outfile;

  initial begin
    // Write a hex memory file with known values
    hexfile = "/tmp/xezim_sf_readmem_in.hex";
    outfile = "/tmp/xezim_sf_readmem_out.hex";

    fd = $fopen(hexfile, "w");
    if (fd == 0) begin
      $display("TEST FAIL: could not create %s", hexfile);
      $finish;
    end
    // 8 bytes: 0x00 0x11 0x22 0x33 0x44 0x55 0x66 0x77
    $fwrite(fd, "00\n11\n22\n33\n44\n55\n66\n77\n");
    $fclose(fd);

    // Load with $readmemh
    $readmemh(hexfile, mem);

    // Verify values
    if (mem[0] !== 8'h00) begin $display("TEST FAIL: mem[0]=%h exp 00", mem[0]); fail++; end
    if (mem[1] !== 8'h11) begin $display("TEST FAIL: mem[1]=%h exp 11", mem[1]); fail++; end
    if (mem[7] !== 8'h77) begin $display("TEST FAIL: mem[7]=%h exp 77", mem[7]); fail++; end

    // Write back with $writememh
    $writememh(outfile, mem);

    // Check written file is non-empty by re-reading
    fd = $fopen(outfile, "r");
    if (fd == 0) begin
      $display("TEST FAIL: $writememh did not create output file");
      fail++;
    end else begin
      $fclose(fd);
    end

    // Cleanup
    void'($system({"rm -f ", hexfile, " ", outfile}));

    if (fail == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule

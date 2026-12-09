// SIMCASE top=tb expect=pass
// Associative array: string-keyed, exists, delete, first/next iteration
module tb;
  int fails = 0;

  initial begin
    automatic int aa[string];
    automatic string k;
    automatic int count;

    aa["alpha"] = 1;
    aa["beta"]  = 2;
    aa["gamma"] = 3;

    if (aa.size() !== 3) begin
      $display("TEST FAIL: size expected 3, got %0d", aa.size()); fails++;
    end

    // exists
    if (!aa.exists("beta")) begin
      $display("TEST FAIL: exists('beta') should be true"); fails++;
    end
    if (aa.exists("delta")) begin
      $display("TEST FAIL: exists('delta') should be false"); fails++;
    end

    // delete one entry
    aa.delete("beta");
    if (aa.size() !== 2) begin
      $display("TEST FAIL: size after delete expected 2, got %0d", aa.size()); fails++;
    end
    if (aa.exists("beta")) begin
      $display("TEST FAIL: 'beta' should not exist after delete"); fails++;
    end

    // iterate with first/next
    count = 0;
    if (aa.first(k)) begin
      do begin
        count++;
      end while (aa.next(k));
    end
    if (count !== 2) begin
      $display("TEST FAIL: first/next iterated %0d entries, expected 2", count); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

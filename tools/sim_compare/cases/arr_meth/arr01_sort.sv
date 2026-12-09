// SIMCASE top=tb expect=pass
// Array methods: sort, rsort, reverse (dynamic arrays)
module tb;
  int fails = 0;

  function automatic void check_sorted_asc(int a[]);
    for (int i = 1; i < a.size(); i++) begin
      if (a[i] < a[i-1]) begin
        $display("TEST FAIL: sort: not ascending at [%0d]=%0d vs [%0d]=%0d",
                 i, a[i], i-1, a[i-1]);
        // Use outer scope fails directly
      end
    end
  endfunction

  function automatic void check_sorted_desc(int a[]);
    for (int i = 1; i < a.size(); i++) begin
      if (a[i] > a[i-1]) begin
        $display("TEST FAIL: rsort: not descending at [%0d]=%0d vs [%0d]=%0d",
                 i, a[i], i-1, a[i-1]);
      end
    end
  endfunction

  initial begin
    automatic int a[] = '{5, 2, 8, 1, 9, 3};

    // sort ascending
    a.sort();
    begin
      automatic int expected[] = '{1, 2, 3, 5, 8, 9};
      foreach (a[i]) begin
        if (a[i] !== expected[i]) begin
          $display("TEST FAIL: sort a[%0d] expected %0d got %0d", i, expected[i], a[i]);
          fails++;
        end
      end
    end

    // rsort descending
    a.rsort();
    begin
      automatic int expected[] = '{9, 8, 5, 3, 2, 1};
      foreach (a[i]) begin
        if (a[i] !== expected[i]) begin
          $display("TEST FAIL: rsort a[%0d] expected %0d got %0d", i, expected[i], a[i]);
          fails++;
        end
      end
    end

    // reverse
    a.reverse();
    begin
      automatic int expected[] = '{1, 2, 3, 5, 8, 9};
      foreach (a[i]) begin
        if (a[i] !== expected[i]) begin
          $display("TEST FAIL: reverse a[%0d] expected %0d got %0d", i, expected[i], a[i]);
          fails++;
        end
      end
    end

    // sort with key (sort by absolute value)
    begin
      automatic int b[] = '{-3, 1, -7, 2, -1, 5};
      automatic int is_sorted = 1;
      automatic int prev_abs = 0;
      b.sort() with (item < 0 ? -item : item);
      foreach (b[i]) begin
        automatic int abs_val = b[i] < 0 ? -b[i] : b[i];
        if (abs_val < prev_abs) is_sorted = 0;
        prev_abs = abs_val;
      end
      if (!is_sorted) begin
        $display("TEST FAIL: sort-with-key: not sorted by absolute value");
        fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

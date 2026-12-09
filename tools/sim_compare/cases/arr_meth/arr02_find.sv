// SIMCASE top=tb expect=pass
// Array methods: find, find_first, find_last, find_index, min, max, sum, unique
module tb;
  int fails = 0;

  initial begin
    automatic int a[] = '{5, 2, 8, 2, 9, 3, 8};
    automatic int found[];
    automatic int indices[];

    // find: returns all elements matching condition
    found = a.find() with (item > 5);
    if (found.size() !== 3) begin
      $display("TEST FAIL: find(>5) expected 3 elements, got %0d", found.size()); fails++;
    end

    // find_first: returns first matching element
    found = a.find_first() with (item > 5);
    if (found.size() !== 1 || found[0] !== 8) begin
      $display("TEST FAIL: find_first(>5) expected [8], got size=%0d val=%0d",
               found.size(), found.size() > 0 ? found[0] : -1); fails++;
    end

    // find_last: returns last matching element
    found = a.find_last() with (item > 5);
    if (found.size() !== 1 || found[0] !== 8) begin
      $display("TEST FAIL: find_last(>5) expected [8], got size=%0d val=%0d",
               found.size(), found.size() > 0 ? found[0] : -1); fails++;
    end

    // find_first_index: returns first matching index
    indices = a.find_first_index() with (item > 5);
    if (indices.size() !== 1 || indices[0] !== 2) begin
      $display("TEST FAIL: find_first_index(>5) expected [2], got size=%0d val=%0d",
               indices.size(), indices.size() > 0 ? indices[0] : -1); fails++;
    end

    // min / max
    found = a.min();
    if (found.size() !== 1 || found[0] !== 2) begin
      $display("TEST FAIL: min() expected [2], got %0d", found.size() > 0 ? found[0] : -1); fails++;
    end
    found = a.max();
    if (found.size() !== 1 || found[0] !== 9) begin
      $display("TEST FAIL: max() expected [9], got %0d", found.size() > 0 ? found[0] : -1); fails++;
    end

    // sum
    begin
      automatic int s = a.sum();
      if (s !== 37) begin
        $display("TEST FAIL: sum() expected 37, got %0d", s); fails++;
      end
    end

    // unique: removes duplicates preserving first occurrence order
    found = a.unique();
    if (found.size() !== 5) begin // {5,2,8,9,3} = 5 unique values
      $display("TEST FAIL: unique() expected 5 elements, got %0d", found.size()); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

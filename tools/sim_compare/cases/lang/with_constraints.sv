// SIMCASE top=tb expect=pass
// 'with' clause for array methods: sort, find, sum with complex expressions
typedef struct { int score; string name; } Student;

module tb;
  int fails = 0;
  initial begin
    // Sort with descending order (rsort by field)
    begin
      automatic Student students[] = new[4];
      students[0] = '{score: 75, name: "Alice"};
      students[1] = '{score: 92, name: "Bob"};
      students[2] = '{score: 68, name: "Carol"};
      students[3] = '{score: 85, name: "Dave"};

      students.rsort() with (item.score);  // descending by score

      if (students[0].score !== 92) begin
        $display("TEST FAIL: rsort[0] expected 92, got %0d", students[0].score); fails++;
      end
      if (students[3].score !== 68) begin
        $display("TEST FAIL: rsort[3] expected 68, got %0d", students[3].score); fails++;
      end
    end

    // find with complex condition
    begin
      automatic int vals[] = '{3, 7, 2, 8, 5, 1, 9, 4};
      automatic int found[];
      found = vals.find() with (item > 5);
      if (found.size() !== 3) begin  // 7, 8, 9
        $display("TEST FAIL: find(>5) expected 3 results, got %0d", found.size()); fails++;
      end
    end

    // sum with conditional (count odd numbers)
    begin
      automatic int nums[] = '{1, 2, 3, 4, 5, 6, 7, 8, 9, 10};
      automatic int odd_count = nums.sum() with (int'(item[0] == 1'b1));
      if (odd_count !== 5) begin  // 1,3,5,7,9 are odd
        $display("TEST FAIL: sum(odd) expected 5, got %0d", odd_count); fails++;
      end
    end

    // unique with identity
    begin
      automatic int dupes[] = '{1, 2, 2, 3, 3, 3, 4};
      automatic int uvals[$] = dupes.unique();
      if (uvals.size() !== 4) begin  // 1,2,3,4
        $display("TEST FAIL: unique size expected 4, got %0d", uvals.size()); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

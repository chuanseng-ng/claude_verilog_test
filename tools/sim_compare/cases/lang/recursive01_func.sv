// SIMCASE top=tb expect=pass
// Recursive functions and tasks (automatic required for local state)
module tb;
  int fails = 0;

  // Recursive factorial
  function automatic int factorial(input int n);
    if (n <= 1) return 1;
    return n * factorial(n - 1);
  endfunction

  // Recursive fibonacci
  function automatic int fib(input int n);
    if (n <= 1) return n;
    return fib(n-1) + fib(n-2);
  endfunction

  // Recursive sum of array elements
  function automatic int sum_arr(input int arr[], input int idx);
    if (idx < 0) return 0;
    return arr[idx] + sum_arr(arr, idx - 1);
  endfunction

  initial begin
    // Factorial
    if (factorial(0) !== 1) begin
      $display("TEST FAIL: factorial(0) expected 1, got %0d", factorial(0)); fails++;
    end
    if (factorial(5) !== 120) begin
      $display("TEST FAIL: factorial(5) expected 120, got %0d", factorial(5)); fails++;
    end
    if (factorial(10) !== 3628800) begin
      $display("TEST FAIL: factorial(10) expected 3628800, got %0d", factorial(10)); fails++;
    end

    // Fibonacci
    if (fib(0) !== 0) begin
      $display("TEST FAIL: fib(0) expected 0, got %0d", fib(0)); fails++;
    end
    if (fib(10) !== 55) begin
      $display("TEST FAIL: fib(10) expected 55, got %0d", fib(10)); fails++;
    end

    // Recursive sum
    begin
      automatic int a[] = '{1, 2, 3, 4, 5};
      automatic int s = sum_arr(a, 4);
      if (s !== 15) begin
        $display("TEST FAIL: sum_arr expected 15, got %0d", s); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

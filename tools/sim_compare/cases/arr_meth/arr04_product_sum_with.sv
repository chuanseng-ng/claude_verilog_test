// SIMCASE top=tb expect=pass
// Array methods: sum/product with expression, sort with key on struct array
typedef struct packed {
  int  val;
  byte id;
} Item;

module tb;
  int fails = 0;

  initial begin
    automatic int a[] = '{1, 2, 3, 4, 5};
    automatic int s, p;

    // sum with doubling
    s = a.sum() with (item * 2);
    if (s !== 30) begin
      $display("TEST FAIL: sum(item*2) expected 30, got %0d", s); fails++;
    end

    // product
    p = a.product();
    if (p !== 120) begin
      $display("TEST FAIL: product() expected 120, got %0d", p); fails++;
    end

    // sum with condition (count elements > 2)
    s = a.sum() with (int'(item > 2));
    if (s !== 3) begin
      $display("TEST FAIL: sum(item>2) expected 3, got %0d", s); fails++;
    end

    // sort struct array by .val field
    begin
      automatic Item items[] = new[3];
      items[0] = '{val: 30, id: 8'h03};
      items[1] = '{val: 10, id: 8'h01};
      items[2] = '{val: 20, id: 8'h02};
      items.sort() with (item.val);
      if (items[0].val !== 10 || items[1].val !== 20 || items[2].val !== 30) begin
        $display("TEST FAIL: struct sort by .val: %0d %0d %0d",
                 items[0].val, items[1].val, items[2].val); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

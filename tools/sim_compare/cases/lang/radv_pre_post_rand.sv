// SIMCASE top=tb expect=pass
// pre_randomize and post_randomize hooks.
// pre: sets pre_called flag; post: checks x < 100, sets post_called.
// Verify: (a) both called each iteration, (b) post sees new x value,
// (c) order is pre → randomize → post.
class hook_c;
  rand int x;
  constraint c { x inside {[0:99]}; }
  int pre_called;
  int post_called;
  int post_x_bad;
  int order_ok;    // pre sets to 1, post checks it's already 1
  function void pre_randomize();
    pre_called++;
    order_ok = 1;
  endfunction
  function void post_randomize();
    post_called++;
    if (x < 0 || x > 99) post_x_bad++;
    if (order_ok != 1) post_x_bad++;  // pre must run first
    order_ok = 0;
  endfunction
endclass

module tb;
  hook_c obj;
  initial begin
    obj = new;
    obj.pre_called  = 0;
    obj.post_called = 0;
    obj.post_x_bad  = 0;
    obj.order_ok    = 0;
    for (int i = 0; i < 20; i++)
      void'(obj.randomize());
    if (obj.pre_called != 20)
      $display("TEST FAIL: pre_randomize called %0d times, expected 20", obj.pre_called);
    else if (obj.post_called != 20)
      $display("TEST FAIL: post_randomize called %0d times, expected 20", obj.post_called);
    else if (obj.post_x_bad != 0)
      $display("TEST FAIL: post_randomize saw x out of range or wrong order %0d times", obj.post_x_bad);
    else
      $display("TEST PASS");
  end
endmodule

// SIMCASE top=tb timeout=60
// Shallow copy (new <handle>), user-written deep clone, aliasing, class in assoc array/queue.
class inner; int x; function new(int x=0); this.x = x; endfunction endclass
class outer;
  int a; inner in; string s; int arr[3];
  function new(); in = new(1); a = 1; s = "o"; arr = '{1,2,3}; endfunction
  function outer clone();
    outer o = new();
    o.a = a; o.s = s; o.arr = arr;
    o.in = new(in.x);
    return o;
  endfunction
endclass
module tb;
  int fails = 0;
  outer p, q, r, al;
  outer q_[$];
  outer m[string];
  initial begin
    p = new();
    p.a = 10; p.in.x = 20; p.s = "hello"; p.arr[1] = 99;
    q = new p;                       // shallow copy
    if (q == p) begin fails++; $display("copy is same handle"); end
    if (q.a != 10 || q.s != "hello" || q.arr[1] != 99) begin fails++; $display("shallow copy fields"); end
    if (q.in != p.in) begin fails++; $display("shallow copy must share inner"); end
    q.a = 11; q.arr[1] = 5;
    if (p.a != 10 || p.arr[1] != 99) begin fails++; $display("copy not independent for value fields"); end
    p.in.x = 21;
    if (q.in.x != 21) begin fails++; $display("inner not shared"); end
    r = p.clone();
    p.in.x = 22;
    if (r.in.x != 21) begin fails++; $display("deep clone shares inner"); end
    al = p; al.a = 77;
    if (p.a != 77) begin fails++; $display("al"); end
    q_.push_back(p); q_.push_back(r);
    q_[0].a = 5;
    if (p.a != 5) begin fails++; $display("queue holds handles"); end
    m["k"] = p;
    if (!m.exists("k") || m["k"] != p) begin fails++; $display("chk line %0d", `__LINE__); end
    if (m.exists("zz")) begin fails++; $display("chk line %0d", `__LINE__); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule

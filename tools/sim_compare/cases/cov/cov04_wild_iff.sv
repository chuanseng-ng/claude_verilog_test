// SIMCASE top=tb timeout=60 expect=pass
// A7 cov case cov04_wild_iff: wildcard bins, iff guards, clock/event sampling, sample() with arguments (19.5.1, 19.8)
module tb;
  bit clk = 0;
  always #5 clk = ~clk;
  bit [3:0] v;
  bit en;
  bit [1:0] k;
  event ev;
  int step;
  function automatic void pc(string n, real r);
    $display("CNT %s=%0d", n, $rtoi(r * 100.0));
  endfunction
  covergroup cg @(posedge clk);
    option.per_instance = 1;
    w:  coverpoint v { wildcard bins w1 = {4'b1??0}; wildcard bins w2 = {4'b?011}; wildcard bins w3 = {4'b0?1?}; }
    g:  coverpoint v iff (en) { bins lo = {[0:7]}; bins hi = {[8:15]}; }
    gx: cross g, k iff (en);
  endgroup
  covergroup cge @(ev);
    option.per_instance = 1;
    p: coverpoint v { bins a = {1}; bins b = {2}; }
  endgroup
  covergroup cga with function sample(bit [3:0] aa, bit ee);
    option.per_instance = 1;
    q: coverpoint aa iff (ee) { bins a = {[0:7]}; bins b = {[8:15]}; }
  endgroup
  cg c1 = new;
  cge c2 = new;
  cga c3 = new;
  task automatic drv(bit [3:0] vv, bit ee, bit [1:0] kk);
    @(negedge clk); v = vv; en = ee; k = kk;
    @(posedge clk); #1;
    step++;
    pc($sformatf("s%0d_cg", step), c1.get_inst_coverage());
    pc($sformatf("s%0d_w", step), c1.w.get_inst_coverage());
    pc($sformatf("s%0d_g", step), c1.g.get_inst_coverage());
    pc($sformatf("s%0d_gx", step), c1.gx.get_inst_coverage());
  endtask
  initial begin
    drv(4'b1000, 0, 0); drv(4'b1010, 1, 1); drv(4'b0011, 1, 0); drv(4'b0110, 0, 1); drv(4'b1011, 1, 2);
    drv(4'b0111, 0, 3); drv(4'b0010, 1, 0);
    // event-sampled group: ->ev samples v at that moment
    v = 1; -> ev; #1; pc("ev_a", c2.get_inst_coverage());
    v = 5; -> ev; #1; pc("ev_miss", c2.get_inst_coverage());
    v = 2; -> ev; #1; pc("ev_b", c2.get_inst_coverage());
    c3.sample(4'd3, 1'b0); pc("a_0", c3.get_inst_coverage());
    c3.sample(4'd3, 1'b1); pc("a_1", c3.get_inst_coverage());
    c3.sample(4'd9, 1'b1); pc("a_2", c3.get_inst_coverage());
    $display("TEST PASS");
    $finish;
  end
endmodule

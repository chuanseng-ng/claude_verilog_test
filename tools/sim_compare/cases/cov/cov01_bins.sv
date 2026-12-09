// SIMCASE top=tb timeout=60 expect=pass
// A7 cov case cov01_bins: value/range/array/auto/default bins; coverage trajectory after each sample() (IEEE 1800 19.5)
module tb;
  bit [3:0] v;
  bit [1:0] k;
  int step;
  function automatic void pc(string n, real r);
    $display("CNT %s=%0d", n, $rtoi(r * 100.0));
  endfunction
  covergroup cg;
    option.per_instance = 1;
    cp_val: coverpoint v {
      bins zero   = {0};
      bins lo     = {[1:3]};
      bins mid[]  = {[4:7]};
      bins hi[2]  = {[8:15]};
      bins oth    = default;
    }
    cp_auto: coverpoint v { option.auto_bin_max = 4; }
    cp_auto2: coverpoint k;
    cp_list: coverpoint v { bins l = {1, 3, 5, [9:10]}; bins m[] = {2, 4, 6}; }
    cp_expr: coverpoint (v + 4'd1) { bins one = {1}; bins big = {[10:15]}; }
    cp_ign: coverpoint v { ignore_bins ig = {[12:15]}; bins a = {[0:7]}; bins b = {[8:11]}; }
  endgroup
  cg c = new;
  task automatic smp(bit [3:0] vv, bit [1:0] kk);
    v = vv; k = kk; c.sample(); step++;
    pc($sformatf("s%0d_cg", step), c.get_inst_coverage());
    pc($sformatf("s%0d_val", step), c.cp_val.get_inst_coverage());
    pc($sformatf("s%0d_auto", step), c.cp_auto.get_inst_coverage());
    pc($sformatf("s%0d_auto2", step), c.cp_auto2.get_inst_coverage());
    pc($sformatf("s%0d_list", step), c.cp_list.get_inst_coverage());
    pc($sformatf("s%0d_expr", step), c.cp_expr.get_inst_coverage());
    pc($sformatf("s%0d_ign", step), c.cp_ign.get_inst_coverage());
  endtask
  initial begin
    smp(0, 0); smp(5, 1); smp(5, 1); smp(9, 2); smp(15, 3); smp(2, 0); smp(12, 2); smp(10, 1);
    $display("TEST PASS");
    $finish;
  end
endmodule

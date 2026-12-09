// SIMCASE top=tb timeout=60 expect=pass
// A7 cov case cov03_trans: transition bins, repetition, sets, ignore/illegal value bins (19.5.1)
module tb;
  bit [3:0] v;
  int step;
  function automatic void pc(string n, real r);
    $display("CNT %s=%0d", n, $rtoi(r * 100.0));
  endfunction
  covergroup cg;
    option.per_instance = 1;
    t1: coverpoint v { bins t12 = (1 => 2); bins t123 = (1 => 2 => 3); bins ts = (1, 5 => 3); bins tr = ([0:1] => [2:3]); }
    t2: coverpoint v { bins r3 = (4 [* 3]); bins r23 = (6 [* 2:3]); bins g2 = (7 [-> 2]); bins n2 = (8 [= 2]); }
    t3: coverpoint v { bins l[] = (1 => 2), (5 => 6); bins a[] = (10 => 11, 12); }
    t4: coverpoint v { bins a = {[0:7]}; ignore_bins ig = {8, 9}; illegal_bins il = {15}; bins b = {[10:14]}; }
  endgroup
  cg c = new;
  task automatic smp(bit [3:0] vv);
    v = vv; c.sample(); step++;
    pc($sformatf("s%0d_cg", step), c.get_inst_coverage());
    pc($sformatf("s%0d_t1", step), c.t1.get_inst_coverage());
    pc($sformatf("s%0d_t2", step), c.t2.get_inst_coverage());
    pc($sformatf("s%0d_t3", step), c.t3.get_inst_coverage());
    pc($sformatf("s%0d_t4", step), c.t4.get_inst_coverage());
  endtask
  initial begin
    // 1 2 3 : t12 t123 ; 0 2 : tr ; 4 4 4 : r3 ; 6 6 6 : r23 ; 7 0 7 : g2 ; 8 0 8 : n2 ; 5 6 ; 10 12 ; 9
    smp(1); smp(2); smp(3); smp(0); smp(2); smp(4); smp(4); smp(4);
    smp(6); smp(6); smp(6); smp(7); smp(0); smp(7); smp(8); smp(1); smp(8);
    smp(5); smp(6); smp(10); smp(12); smp(9); smp(11);
    $display("TEST PASS");
    $finish;
  end
endmodule

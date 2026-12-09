// SIMCASE top=tb timeout=60 expect=pass
// A7 cov case cov05_options: at_least, weight, per_instance, merge_instances, get_coverage vs get_inst_coverage, start/stop (19.7, 19.9, 19.11)
module tb;
  bit [1:0] v, u;
  function automatic void pc(string n, real r);
    $display("CNT %s=%0d", n, $rtoi(r * 100.0));
  endfunction
  covergroup cg (int al);
    option.per_instance = 1;
    option.at_least = al;
    type_option.merge_instances = 1;
    a: coverpoint v { bins b0 = {0}; bins b1 = {1}; bins b2 = {2}; bins b3 = {3}; option.weight = 3; }
    b: coverpoint u { bins b0 = {0}; bins b1 = {[1:3]}; option.weight = 1; }
  endgroup
  covergroup cgw;
    option.weight = 2;
    a: coverpoint v { bins b0 = {0}; bins b1 = {1}; option.weight = 0; }
    b: coverpoint u { bins b0 = {0}; bins b1 = {1}; bins b2 = {2}; }
  endgroup
  cg c1 = new(1);
  cg c2 = new(2);
  cgw c3 = new;
  int cov_i, tot_i;
  initial begin
    v = 0; u = 0; c1.sample(); c2.sample(); c3.sample();
    pc("t1_c1", c1.get_inst_coverage()); pc("t1_c2", c2.get_inst_coverage());
    v = 1; u = 1; c1.sample(); c2.sample(); c3.sample();
    v = 1; u = 1; c1.sample(); c2.sample(); c3.sample();
    pc("t2_c1", c1.get_inst_coverage()); pc("t2_c2", c2.get_inst_coverage());
    pc("t2_c1a", c1.a.get_inst_coverage()); pc("t2_c2a", c2.a.get_inst_coverage());
    pc("t2_c3", c3.get_inst_coverage()); pc("t2_c3a", c3.a.get_inst_coverage()); pc("t2_c3b", c3.b.get_inst_coverage());
    pc("t2_type", cg::get_coverage());
    pc("t2_sys", $get_coverage());
    cov_i = 0; tot_i = 0;
    pc("t2_c1_ct", c1.get_inst_coverage(cov_i, tot_i));
    $display("CNT t2_c1_cov=%0d", cov_i); $display("CNT t2_c1_tot=%0d", tot_i);
    c1.stop(); v = 2; u = 2; c1.sample(); c1.start();
    pc("t3_c1_stopped", c1.get_inst_coverage());
    c1.sample();
    pc("t3_c1_started", c1.get_inst_coverage());
    c2.option.at_least = 1;
    pc("t3_c2_rt", c2.get_inst_coverage());
    $display("CNT opt_al1=%0d CNT opt_al2=%0d", c1.option.at_least, c2.option.at_least);
    $display("TEST PASS");
    $finish;
  end
endmodule

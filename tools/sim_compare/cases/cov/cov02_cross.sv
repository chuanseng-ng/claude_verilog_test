// SIMCASE top=tb timeout=60 expect=pass
// A7 cov case cov02_cross: automatic cross, user-defined cross bins, binsof/intersect, ignore_bins in cross (19.6)
module tb;
  bit [1:0] x, y;
  bit z;
  int step;
  function automatic void pc(string n, real r);
    $display("CNT %s=%0d", n, $rtoi(r * 100.0));
  endfunction
  covergroup cg;
    option.per_instance = 1;
    cx: coverpoint x { bins x0 = {0}; bins x1 = {1}; bins xh = {[2:3]}; }
    cy: coverpoint y { bins y0 = {0}; bins y1 = {1}; bins yh = {[2:3]}; }
    cz: coverpoint z;
    auto_x: cross cx, cy;
    three: cross cx, cy, cz;
    ign: cross cx, cy { ignore_bins i1 = binsof(cx.x0) && binsof(cy.y0); }
    ign2: cross cx, cy { ignore_bins i2 = binsof(cx) intersect {1}; }
    usr: cross cx, cy {
      bins both0 = binsof(cx.x0) && binsof(cy.y0);
      bins xor_  = binsof(cx.x1) || binsof(cy.y1);
      bins rest  = !binsof(cx.x0) && !binsof(cy.y0);
    }
    wth: cross cx, cy { bins w = binsof(cx) with (cx != 0) && binsof(cy.yh); }
  endgroup
  cg c = new;
  task automatic smp(bit [1:0] xx, bit [1:0] yy, bit zz);
    x = xx; y = yy; z = zz; c.sample(); step++;
    pc($sformatf("s%0d_cg", step), c.get_inst_coverage());
    pc($sformatf("s%0d_auto", step), c.auto_x.get_inst_coverage());
    pc($sformatf("s%0d_three", step), c.three.get_inst_coverage());
    pc($sformatf("s%0d_ign", step), c.ign.get_inst_coverage());
    pc($sformatf("s%0d_ign2", step), c.ign2.get_inst_coverage());
    pc($sformatf("s%0d_usr", step), c.usr.get_inst_coverage());
    pc($sformatf("s%0d_wth", step), c.wth.get_inst_coverage());
  endtask
  initial begin
    smp(0, 0, 0); smp(1, 0, 1); smp(2, 1, 0); smp(3, 3, 1); smp(1, 1, 1); smp(0, 2, 0); smp(2, 2, 0);
    $display("TEST PASS");
    $finish;
  end
endmodule

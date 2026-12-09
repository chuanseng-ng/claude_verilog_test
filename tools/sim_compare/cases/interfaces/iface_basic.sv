// SIMCASE top=tb expect=pass
interface bus_if;
  logic [7:0] data;
  logic       valid;
endinterface

module drv_mod(bus_if b);
  initial begin
    b.data  = 8'hAB;
    b.valid = 1'b1;
  end
endmodule

module chk_mod(bus_if b, output logic ok);
  initial begin
    #1;
    ok = (b.data === 8'hAB && b.valid === 1'b1);
  end
endmodule

module tb;
  bus_if bif();
  logic  ok;
  drv_mod u_drv(.b(bif));
  chk_mod u_chk(.b(bif), .ok(ok));
  initial begin
    #2;
    if (ok) $display("TEST PASS");
    else    $display("TEST FAIL: data=%0h valid=%0b", bif.data, bif.valid);
    $finish;
  end
endmodule

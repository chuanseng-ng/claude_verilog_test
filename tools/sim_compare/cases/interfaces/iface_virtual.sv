// SIMCASE top=tb expect=pass
interface bus_if;
  logic [7:0] data;
  logic       valid;
endinterface

class drv_cls;
  virtual bus_if vif;
  function new(virtual bus_if v);
    vif = v;
  endfunction
  task drive(logic [7:0] d, logic v);
    vif.data  = d;
    vif.valid = v;
  endtask
endclass

module tb;
  bus_if bif();
  initial begin
    drv_cls d;
    d = new(bif);
    d.drive(8'hC3, 1'b1);
    #1;
    if (bif.data === 8'hC3 && bif.valid === 1'b1)
      $display("TEST PASS");
    else
      $display("TEST FAIL: data=%0h valid=%0b", bif.data, bif.valid);
    $finish;
  end
endmodule

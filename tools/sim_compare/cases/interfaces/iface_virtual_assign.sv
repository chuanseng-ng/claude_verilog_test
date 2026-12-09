// SIMCASE top=tb expect=pass
interface bus_if;
  logic [7:0] data;
  logic       valid;
endinterface

module tb;
  bus_if bif();
  initial begin
    virtual bus_if vif1;
    virtual bus_if vif2;
    // before assignment vif1 is null
    if (vif1 !== null) begin
      $display("TEST FAIL: vif1 should be null before assignment");
      $finish;
    end
    // assign from actual interface instance
    vif1 = bif;
    if (vif1 === null) begin
      $display("TEST FAIL: vif1 should be non-null after assignment");
      $finish;
    end
    // copy assignment
    vif2 = vif1;
    // drive via vif1, read via vif2 and directly
    vif1.data  = 8'h77;
    vif1.valid = 1'b1;
    #1;
    if (vif2.data === 8'h77 && bif.data === 8'h77 && vif2.valid === 1'b1)
      $display("TEST PASS");
    else
      $display("TEST FAIL: vif2.data=%0h bif.data=%0h", vif2.data, bif.data);
    $finish;
  end
endmodule

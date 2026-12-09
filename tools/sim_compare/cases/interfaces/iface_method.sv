// SIMCASE top=tb expect=pass
interface ctrl_if;
  logic flag;
  task set_flag();
    flag = 1'b1;
  endtask
  task clear_flag();
    flag = 1'b0;
  endtask
endinterface

module tb;
  ctrl_if cif();
  initial begin
    cif.flag = 1'b0;
    cif.set_flag();
    #1;
    if (cif.flag === 1'b1) begin
      cif.clear_flag();
      #1;
      if (cif.flag === 1'b0)
        $display("TEST PASS");
      else
        $display("TEST FAIL: flag should be 0 after clear_flag");
    end else begin
      $display("TEST FAIL: flag should be 1 after set_flag");
    end
    $finish;
  end
endmodule

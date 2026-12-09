// SIMCASE top=tb expect=pass
interface val_if;
  logic [7:0] data;
endinterface

module slot #(parameter int IDX = 0)(val_if v);
  initial v.data = 8'(IDX);
endmodule

module tb;
  val_if vif[4]();
  genvar gi;
  generate
    for (gi = 0; gi < 4; gi++) begin : g_slot
      slot #(.IDX(gi)) u_s(.v(vif[gi]));
    end
  endgenerate

  logic [7:0] r0, r1, r2, r3;
  initial begin
    #1;
    r0 = vif[0].data;
    r1 = vif[1].data;
    r2 = vif[2].data;
    r3 = vif[3].data;
    if (r0 === 8'h00 && r1 === 8'h01 && r2 === 8'h02 && r3 === 8'h03)
      $display("TEST PASS");
    else
      $display("TEST FAIL: %h %h %h %h", r0, r1, r2, r3);
    $finish;
  end
endmodule

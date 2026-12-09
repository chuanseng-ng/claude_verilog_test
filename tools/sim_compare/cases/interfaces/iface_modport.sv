// SIMCASE top=tb expect=pass
interface bus_if;
  logic [7:0] data;
  logic       valid;
  modport master(output data, output valid);
  modport slave (input  data, input  valid);
endinterface

module mst(bus_if.master b);
  initial begin
    b.data  = 8'h5A;
    b.valid = 1'b1;
  end
endmodule

module slv(bus_if.slave b, output logic [7:0] rdata, output logic rvalid);
  initial begin
    #1;
    rdata  = b.data;
    rvalid = b.valid;
  end
endmodule

module tb;
  bus_if bif();
  logic [7:0] rd;
  logic rv;
  mst u_mst(.b(bif));
  slv u_slv(.b(bif), .rdata(rd), .rvalid(rv));
  initial begin
    #2;
    if (rd === 8'h5A && rv === 1'b1) $display("TEST PASS");
    else $display("TEST FAIL: rdata=%0h rvalid=%0b", rd, rv);
    $finish;
  end
endmodule

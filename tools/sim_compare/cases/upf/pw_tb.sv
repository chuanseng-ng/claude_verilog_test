// A9 self-checking power-aware testbench. Feature selection by defines (set on
// each simulator's own command line): HAS_ISO HAS_RET USE_SW BAD_ORDER, and
// the simulator's supply-pad path prefix SUP_PFX (a string literal).
`timescale 1ns/1ps
`ifndef SUP_PFX
 `define SUP_PFX "/pw_tb/dut/"
`endif
`ifdef ISO_LOW
 `define ISO_IDLE 1'b1
`else
 `define ISO_IDLE 1'b0
`endif
module pw_tb;
  import UPF::*;
  logic clk = 0, rst_n = 0, en = 0, we = 0, iso_en = `ISO_IDLE, sw_on = 1;
  logic ret_save = 0, ret_restore = 0;
  logic [3:0] d = 0, rd = 0;
  logic [3:0] acc_o, ret_o, aon_o; logic flag_o;
  pw_top dut (.clk(clk), .rst_n(rst_n), .en(en), .we(we), .iso_en(iso_en),
              .ret_save(ret_save), .ret_restore(ret_restore), .sw_on(sw_on),
              .d(d), .rd(rd), .acc_o(acc_o), .ret_o(ret_o), .aon_o(aon_o),
              .flag_o(flag_o));
  always #5 clk = ~clk;

  int fails = 0, nchk = 0;
  realtime t_iso_on = -1.0, t_off = -1.0;
  task automatic chk(input string what, input logic [3:0] got, input logic [3:0] exp);
    nchk++;
    if (got !== exp) begin fails++; $display("CHK FAIL %s: got %b expected %b (t=%0t)", what, got, exp, $time); end
    else $display("CHK ok   %s = %b", what, got);
  endtask
  task automatic cyc(input int n); repeat (n) @(posedge clk); #1; endtask
  function automatic int sup(input string n, input bit on);
    if (on) return supply_on({`SUP_PFX, n}, (n == "VSS") ? 0.0 : 1.0);
    else    return supply_off({`SUP_PFX, n});
  endfunction
  task automatic power(input bit on);
`ifdef USE_SW
    sw_on = on;
`else
    void'(sup("VDD_SW", on));
`endif
    if (!on) t_off = $realtime;
  endtask
  task automatic iso(input bit on);
`ifdef HAS_ISO
    iso_en = on ^ (`ISO_IDLE); if (on) t_iso_on = $realtime;
`endif
  endtask

  initial begin
    int s;
    #1;
    s = sup("VDD", 1); s = sup("VSS", 1);
`ifndef USE_SW
    s = sup("VDD_SW", 1);
`endif
    cyc(2); rst_n = 1; cyc(1);
    // (a) values before power-down
    d = 4'd3; en = 1; we = 1; rd = 4'ha; cyc(1);
    d = 4'd4; we = 0; cyc(1); en = 0; cyc(1);
    chk("a acc_o before off", acc_o, 4'd7);
    chk("a flag_o before off", {3'b0, flag_o}, 4'd1);
    chk("a ret_o before off", ret_o, 4'ha);
    chk("a aon_o before off", aon_o, 4'd4);
`ifndef BAD_ORDER
    iso(1); #1;
`endif
`ifdef HAS_RET
 `ifndef NO_SAVE
    ret_save = 1; cyc(1); ret_save = 0; #1;
 `endif
`endif
    power(0); #1;
`ifdef BAD_ORDER
    // supply removed with isolation still inactive: outputs must leak X
    chk("e bad-order acc_o leaks X", acc_o, 4'bxxxx);
    iso(1); #1;
`endif
    // (b) corruption / (c) clamps while powered down
    chk("b dut.u_sw.acc corrupt", dut.u_sw.acc, 4'bxxxx);
`ifdef HAS_ISO
    chk("c acc_o clamp0", acc_o, 4'd0);
`ifdef ISO_ALL0
    chk("c flag_o clamp0 (all-outputs strategy)", {3'b0, flag_o}, 4'd0);
`else
    chk("c flag_o clamp1", {3'b0, flag_o}, 4'd1);
`endif
    chk("c ret_o clamp0", ret_o, 4'd0);
`else
    chk("b acc_o X off", acc_o, 4'bxxxx);
    chk("b flag_o X off", {3'b0, flag_o}, 4'b000x);
`endif
`ifdef HAS_RET
    // informational probe only: whether the retained register's own value is visible while off
    $display("PROBE u_ret.r while off = %b (xezim documents 'keeps its value'; save/restore storage semantics differ)", dut.u_ret.r);
`else
    chk("b u_ret.r corrupt", dut.u_ret.r, 4'bxxxx);
`endif
    chk("b aon_o unaffected", aon_o, 4'd4);
    // writes attempted while powered down must be ignored (stress: ret/non-ret both)
    we = 1; rd = 4'h3; en = 1; d = 4'h1; cyc(2); we = 0; en = 0; d = 4'h0;
`ifdef NO_SAVE
`endif
    // power up (isolation still held)
    power(1); #1;
    chk("d acc not reset by power-up (X)", dut.u_sw.acc, 4'bxxxx);
`ifdef HAS_RET
    ret_restore = 1; cyc(1); ret_restore = 0; #1;
`ifdef NO_SAVE
    $display("PROBE restore without prior save: u_ret.r = %b", dut.u_ret.r);
`else
    chk("d ret restored", dut.u_ret.r, 4'ha);
`endif
`else
    chk("d u_ret.r still X after power-up", dut.u_ret.r, 4'bxxxx);
`endif
    rst_n = 0; cyc(2); rst_n = 1; cyc(1);
    chk("d acc after reset", dut.u_sw.acc, 4'd0);
    iso(0); #1;
    chk("d acc_o after iso release", acc_o, 4'd0);
    chk("d flag_o after iso release", {3'b0, flag_o}, 4'd0);
`ifdef HAS_RET
`ifndef NO_SAVE
    chk("d ret_o after restore+release", ret_o, 4'ha);
`endif
`endif
    d = 4'd2; en = 1; cyc(1); en = 0; cyc(1);
    chk("d acc functional again", acc_o, 4'd2);
`ifdef SW_X
    sw_on = 1'bx; #1;
    chk("f switch ctl=x: acc corrupt (UNDETERMINED)", dut.u_sw.acc, 4'bxxxx);
`endif
    // (e) ordering
`ifdef HAS_ISO
    nchk++;
 `ifdef BAD_ORDER
    if (t_off < t_iso_on) $display("CHK ok   e bad order observed: off@%0t before iso@%0t", t_off, t_iso_on);
    else begin fails++; $display("CHK FAIL e order inversion not exercised"); end
 `else
    if (t_iso_on >= 0 && t_iso_on <= t_off) $display("CHK ok   e iso@%0t <= off@%0t", t_iso_on, t_off);
    else begin fails++; $display("CHK FAIL e iso@%0t after off@%0t", t_iso_on, t_off); end
 `endif
`endif
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d of %0d checks", fails, nchk);
    $finish;
  end
endmodule

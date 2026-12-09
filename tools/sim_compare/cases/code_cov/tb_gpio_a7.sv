// SIMCASE top=tb_gpio_a7 timeout=120 expect=pass files=../../../../rtl/soc/apb4_register_bank.sv,../../../../rtl/soc/cdc/cdc_sync.sv,../../../../rtl/periph/gpio_controller.sv defines=SIMULATION
// A7 part 3: fixed directed stimulus for rtl/periph/gpio_controller.sv (APB4). Deterministic; prints CNT lines and TEST PASS.
`timescale 1ns/1ps
module tb_gpio_a7;
  bit clk = 0;
  always #5 clk = ~clk;
  logic rst_n;
  logic psel, penable, pwrite;
  logic [11:0] paddr;
  logic [31:0] pwdata, prdata;
  logic [3:0] pstrb;
  logic pready, pslverr;
  logic [31:0] gpio_out, gpio_oe, gpio_in;
  logic irq;
  int unsigned sig;      // running signature of every read result
  int nerr;              // directed expectations that failed
  int nslv;              // pslverr count

  gpio_controller dut (.clk(clk), .rst_n(rst_n), .psel(psel), .penable(penable), .pwrite(pwrite),
                       .paddr(paddr), .pwdata(pwdata), .pstrb(pstrb), .prdata(prdata), .pready(pready),
                       .pslverr(pslverr), .gpio_out_o(gpio_out), .gpio_oe_o(gpio_oe), .gpio_in_i(gpio_in), .irq_o(irq));

  task automatic apb(input bit wr, input logic [11:0] a, input logic [31:0] d, input logic [3:0] st, output logic [31:0] rd);
    @(posedge clk); #1;
    psel = 1; penable = 0; pwrite = wr; paddr = a; pwdata = d; pstrb = st;
    @(posedge clk); #1;
    penable = 1;
    @(posedge clk);
    while (!pready) @(posedge clk);
    rd = prdata;
    if (pslverr) nslv++;
    #1; psel = 0; penable = 0; pwrite = 0; pwdata = 0;
  endtask
  task automatic wr32(input logic [11:0] a, input logic [31:0] d, input logic [3:0] st = 4'hF);
    logic [31:0] r; apb(1, a, d, st, r);
  endtask
  task automatic rd32(input logic [11:0] a, output logic [31:0] r);
    apb(0, a, 0, 4'hF, r);
    sig = (sig * 32'd33) ^ r ^ {20'b0, a};
  endtask
  task automatic chk(string n, logic [31:0] got, logic [31:0] exp);
    if (got !== exp) begin nerr++; $display("EXPECT-MISMATCH %s got=%h exp=%h", n, got, exp); end
  endtask
  task automatic settle(int n = 4); repeat (n) @(posedge clk); #1; endtask

  logic [31:0] r;
  localparam logic [11:0] DIN = 12'h000, DOUT = 12'h004, DIR = 12'h008, IEN = 12'h00C, ITYPE = 12'h010,
                          IPOL = 12'h014, ISTAT = 12'h018, ICLR = 12'h01C;
  initial begin
    rst_n = 0; psel = 0; penable = 0; pwrite = 0; paddr = 0; pwdata = 0; pstrb = 0; gpio_in = 0; sig = 0;
    repeat (4) @(posedge clk); #1; rst_n = 1; settle();
    // 1. reset values of all registers, plus an unmapped address (expect pslverr path)
    for (int k = 0; k < 8; k++) begin rd32(12'(k * 4), r); chk($sformatf("reset_%0d", k), r, k == 6 ? 32'hFFFFFFFF : 32'h0); end
    rd32(12'h020, r); rd32(12'hFFC, r);
    // 2. output / direction registers, byte strobes
    wr32(DOUT, 32'hA5A5A5A5); wr32(DIR, 32'h0000FFFF); rd32(DOUT, r); chk("dout", r, 32'hA5A5A5A5); rd32(DIR, r); chk("dir", r, 32'h0000FFFF);
    chk("gpio_out", gpio_out, 32'hA5A5A5A5); chk("gpio_oe", gpio_oe, 32'h0000FFFF);
    wr32(DOUT, 32'h11223344, 4'b0101); rd32(DOUT, r); chk("dout_strb", r, 32'hA522A544);
    wr32(DOUT, 32'hFFFFFFFF, 4'b1000); rd32(DOUT, r); chk("dout_strb2", r, 32'hFF22A544);
    // 3. input sampling through the synchroniser
    gpio_in = 32'h0000_00F0; settle(); rd32(DIN, r); chk("din", r, 32'h0000_00F0);
    // 4. level-sensitive IRQ, active-low (reset polarity), masked then unmasked
    rd32(ISTAT, r); wr32(IEN, 32'h0000_000F); settle(2); chk("irq_lvl_low", {31'b0, irq}, 1);
    gpio_in = 32'hFFFF_FFFF; settle(); chk("irq_lvl_gone", {31'b0, irq}, 0); rd32(ISTAT, r);
    wr32(IPOL, 32'hFFFF_FFFF); settle(); chk("irq_lvl_high", {31'b0, irq}, 1); rd32(ISTAT, r);
    wr32(ICLR, 32'hFFFF_FFFF); settle(2); chk("irq_lvl_noclear", {31'b0, irq}, 1);   // level bits ignore CLR
    gpio_in = 0; settle(); chk("irq_lvl_off", {31'b0, irq}, 0);
    // 5. edge-sensitive IRQ: rising on pins 0-3, falling on pins 4-7
    wr32(IEN, 32'h0); wr32(ITYPE, 32'h0000_00FF); wr32(IPOL, 32'h0000_000F); settle(); wr32(ICLR, 32'hFFFF_FFFF); wr32(IEN, 32'h0000_00FF); settle();
    gpio_in = 32'h0000_0005; settle(); rd32(ISTAT, r); chk("edge_rise", r & 32'hFF, 32'h05); chk("irq_edge", {31'b0, irq}, 1);
    wr32(ICLR, 32'h0000_0004, 4'b0001); rd32(ISTAT, r); chk("edge_clr_one", r & 32'hFF, 32'h01);
    wr32(ICLR, 32'h0000_0001, 4'b0010); rd32(ISTAT, r); chk("edge_clr_wrong_lane", r & 32'hFF, 32'h01);   // strobe lane mismatch: not cleared
    gpio_in = 32'h0000_00F5; settle(); gpio_in = 32'h0000_0005; settle(); rd32(ISTAT, r);               // pins 4-7 rise (no event), then fall (event)
    wr32(ICLR, 32'hFFFF_FFFF); settle(); rd32(ISTAT, r); chk("edge_clr_all", r & 32'hFF, 32'h0);
    wr32(IPOL, 32'h0); gpio_in = 32'h0; settle(); rd32(ISTAT, r);                                        // falling edges on 0-3 now
    wr32(ICLR, 32'hFFFF_FFFF); settle();
    // 6. writes to read-only registers must not change them; W1C register reads 0
    wr32(DIN, 32'hDEADBEEF); wr32(ISTAT, 32'hFFFFFFFF); rd32(DIN, r); rd32(ISTAT, r); rd32(ICLR, r); chk("iclr_rd", r, 0);
    // 7. a write that hits the unmapped/odd address space and a pstrb==0 write
    wr32(12'h024, 32'h1); wr32(DOUT, 32'h0, 4'b0000); rd32(DOUT, r);
    // 8. mid-run reset clears state
    wr32(DOUT, 32'h12345678); wr32(IEN, 32'h1); rst_n = 0; settle(2); rst_n = 1; settle(); rd32(DOUT, r); chk("rst_dout", r, 0); rd32(IEN, r); chk("rst_ien", r, 0);
    $display("CNT sig=%0d", sig); $display("CNT pslverr=%0d", nslv); $display("CNT nerr=%0d", nerr);
    if (nerr == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d expectation mismatches", nerr);
    $finish;
  end
endmodule

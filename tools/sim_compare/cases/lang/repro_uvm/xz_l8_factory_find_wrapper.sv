// Needs UVM: xezim: XEZIM_UVM_DIR=<uvm-checkout> XEZIM_UVM_VERSION=1800.2-2017 xezim --simulate -uvm -s t xz_l8_factory_find_wrapper.sv
//            vcs: vcs -full64 -sverilog -ntb_opts uvm-ieee ... ; xrun: xrun -sv -uvm -uvmhome <CDNS-IEEE> ...
// uvm_factory::find_wrapper_by_name(name) must return the registered proxy for a class registered with `uvm_component_utils.
import uvm_pkg::*;
`include "uvm_macros.svh"
class mycomp extends uvm_component;
  `uvm_component_utils(mycomp)
  function new(string n, uvm_component p); super.new(n, p); endfunction
endclass
class myobj extends uvm_object;
  `uvm_object_utils(myobj)
  function new(string n = "myobj"); super.new(n); endfunction
endclass
module t;
  initial begin
    uvm_factory f = uvm_factory::get();
    uvm_object_wrapper w1 = f.find_wrapper_by_name("mycomp");
    uvm_object_wrapper w2 = f.find_wrapper_by_name("myobj");
    uvm_object_wrapper w3 = f.find_wrapper_by_name("nonesuch");
    $display("find_wrapper_by_name(nonesuch)=%s", (w3 == null) ? "null" : w3.get_type_name());
    $display("find_wrapper_by_name(mycomp)=%s find_wrapper_by_name(myobj)=%s", (w1 == null) ? "null" : w1.get_type_name(), (w2 == null) ? "null" : w2.get_type_name());
    if (w1 != null && w2 != null && w3 == null) $display("TEST PASS"); else $display("TEST FAIL");
    $finish;
  end
endmodule

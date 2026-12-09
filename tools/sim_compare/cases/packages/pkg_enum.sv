// SIMCASE top=tb expect=pass
package state_pkg;
  typedef enum int { IDLE=0, RUNNING=1, DONE=2 } state_t;
endpackage

module tb;
  import state_pkg::*;

  state_t state;
  string  sname;

  always_comb begin
    case (state)
      IDLE:    sname = "IDLE";
      RUNNING: sname = "RUNNING";
      DONE:    sname = "DONE";
      default: sname = "UNKNOWN";
    endcase
  end

  initial begin
    state = IDLE;    #1;
    if (sname != "IDLE")    begin $display("TEST FAIL: IDLE name=%s", sname); $finish; end
    state = RUNNING; #1;
    if (sname != "RUNNING") begin $display("TEST FAIL: RUNNING name=%s", sname); $finish; end
    state = DONE;    #1;
    if (sname != "DONE")    begin $display("TEST FAIL: DONE name=%s", sname); $finish; end
    if (int'(DONE) !== 2)   begin $display("TEST FAIL: DONE value=%0d", int'(DONE)); $finish; end
    $display("TEST PASS");
  end
endmodule

// SIMCASE top=tb expect=pass
// Qualified import resolves name collision: when two packages export the same
// identifier, using pkg::name explicitly (not wildcard) must succeed.
package p1;
  parameter int FOO = 1;
endpackage

package p2;
  parameter int FOO = 2;
endpackage

module tb;
  // Use qualified access to disambiguate -- no wildcard import
  initial begin
    if (p1::FOO !== 1) begin $display("TEST FAIL: p1::FOO=%0d", p1::FOO); $finish; end
    if (p2::FOO !== 2) begin $display("TEST FAIL: p2::FOO=%0d", p2::FOO); $finish; end
    $display("TEST PASS");
  end
endmodule

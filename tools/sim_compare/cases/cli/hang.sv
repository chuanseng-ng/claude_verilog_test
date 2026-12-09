// free-running clock with no $finish: truncated by --max-time (used by retest_repros.py, XZ-007)
module tb; logic c=0; always #1 c=~c; endmodule

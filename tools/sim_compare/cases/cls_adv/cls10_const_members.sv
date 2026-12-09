// SIMCASE top=tb expect=pass
// const and static const class members
class Config;
  static const int MAX_SIZE  = 128;
  static const string VENDOR = "ACME";

  const int instance_id;
  int       value;

  function new(int id, int v);
    instance_id = id;   // const set only in new()
    value = v;
  endfunction

  function string describe();
    describe = $sformatf("Config[%0d] val=%0d vendor=%s", instance_id, value, VENDOR);
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic Config c1 = new(1, 42);
    automatic Config c2 = new(2, 99);

    // Static const is shared
    if (Config::MAX_SIZE !== 128) begin
      $display("TEST FAIL: MAX_SIZE expected 128, got %0d", Config::MAX_SIZE); fails++;
    end
    if (Config::VENDOR != "ACME") begin
      $display("TEST FAIL: VENDOR expected 'ACME', got '%s'", Config::VENDOR); fails++;
    end

    // Instance const: each instance has own id
    if (c1.instance_id !== 1) begin
      $display("TEST FAIL: c1.instance_id expected 1, got %0d", c1.instance_id); fails++;
    end
    if (c2.instance_id !== 2) begin
      $display("TEST FAIL: c2.instance_id expected 2, got %0d", c2.instance_id); fails++;
    end

    // describe() uses both
    begin
      automatic string s = c1.describe();
      if (s != "Config[1] val=42 vendor=ACME") begin
        $display("TEST FAIL: describe expected 'Config[1] val=42 vendor=ACME', got '%s'", s); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// IPC: typed mailbox with class objects — producer/consumer pattern
class Packet;
  int id;
  byte data[];
  function new(int i, int sz);
    id = i;
    data = new[sz];
    foreach (data[j]) data[j] = byte'(j);
  endfunction
endclass

module tb;
  mailbox #(Packet) chan;
  Packet p;
  int fails = 0;

  initial begin
    chan = new(0); // unbounded

    // Producer: put 3 packets
    begin : put_loop
      int i;
      for (i = 0; i < 3; i++) begin
        automatic Packet pkt = new(i, i+1);
        chan.put(pkt);
      end
    end

    if (chan.num() !== 3) begin
      $display("TEST FAIL: chan.num() expected 3, got %0d", chan.num()); fails++;
    end

    // Consumer: get and verify
    begin : get_loop
      int i;
      for (i = 0; i < 3; i++) begin
        chan.get(p);
        if (p.id !== i) begin
          $display("TEST FAIL: packet id expected %0d, got %0d", i, p.id); fails++;
        end
        if (p.data.size() !== i+1) begin
          $display("TEST FAIL: data size expected %0d, got %0d", i+1, p.data.size()); fails++;
        end
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Class with queue of objects, queue manipulation in class methods
class Item;
  int id;
  string name;
  function new(int i, string n);
    id = i; name = n;
  endfunction
endclass

class ItemList;
  local Item q[$];

  function void add(Item it);
    q.push_back(it);
  endfunction

  function int size();
    size = q.size();
  endfunction

  function Item get(int idx);
    get = q[idx];
  endfunction

  function void remove_first();
    if (q.size() > 0)
      void'(q.pop_front());
  endfunction

  function Item find_by_id(int target_id);
    foreach (q[i]) begin
      if (q[i].id == target_id) return q[i];
    end
    return null;
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic ItemList list = new();
    automatic Item found;

    begin
      automatic Item a = new(1, "alpha");
      automatic Item b = new(2, "beta");
      automatic Item c = new(3, "gamma");
      list.add(a);
      list.add(b);
      list.add(c);
    end

    if (list.size() !== 3) begin
      $display("TEST FAIL: size expected 3, got %0d", list.size()); fails++;
    end

    // find_by_id
    found = list.find_by_id(2);
    if (found == null || found.name != "beta") begin
      $display("TEST FAIL: find_by_id(2) expected 'beta'"); fails++;
    end

    // find non-existent
    found = list.find_by_id(99);
    if (found != null) begin
      $display("TEST FAIL: find_by_id(99) should return null"); fails++;
    end

    // remove_first removes id=1
    list.remove_first();
    if (list.size() !== 2) begin
      $display("TEST FAIL: size after remove_first expected 2, got %0d", list.size()); fails++;
    end
    begin
      automatic Item first = list.get(0);
      if (first.id !== 2) begin
        $display("TEST FAIL: after remove_first, first item should be id=2, got %0d", first.id); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

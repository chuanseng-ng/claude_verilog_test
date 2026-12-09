// SIMCASE top=tb expect=pass
// $cast with polymorphic class handles — runtime type checking
class Animal;
  virtual function string speak();
    speak = "...";
  endfunction
endclass

class Dog extends Animal;
  virtual function string speak();
    speak = "woof";
  endfunction
endclass

class Cat extends Animal;
  virtual function string speak();
    speak = "meow";
  endfunction
endclass

module tb;
  int fails = 0;
  initial begin
    automatic Animal a;
    automatic Dog    d;
    automatic Cat    c;

    // Upcast: assign Dog to Animal handle
    begin
      automatic Dog tmp_d = new();
      a = tmp_d;
    end
    if (a.speak() != "woof") begin
      $display("TEST FAIL: virtual dispatch: expected 'woof', got '%s'", a.speak()); fails++;
    end

    // Downcast succeeds: $cast Dog <- Animal-holding-Dog
    if (!$cast(d, a)) begin
      $display("TEST FAIL: $cast Dog should succeed"); fails++;
    end else if (d.speak() != "woof") begin
      $display("TEST FAIL: downcast Dog expected 'woof', got '%s'", d.speak()); fails++;
    end

    // Downcast fails: $cast Cat <- Animal-holding-Dog
    begin
      automatic Cat tmp_c;
      if ($cast(tmp_c, a)) begin
        $display("TEST FAIL: $cast Cat on a Dog handle should fail"); fails++;
      end
    end

    // Assign Cat to Animal handle, downcast back
    begin
      automatic Cat tmp_c2 = new();
      a = tmp_c2;
    end
    if (!$cast(c, a)) begin
      $display("TEST FAIL: $cast Cat should succeed"); fails++;
    end else if (c.speak() != "meow") begin
      $display("TEST FAIL: downcast Cat expected 'meow', got '%s'", c.speak()); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

// SIMCASE top=tb expect=pass
// Virtual (abstract) class with pure virtual methods
virtual class Shape;
  pure virtual function real area();
  pure virtual function string name();
  virtual function string describe();
    return $sformatf("%s: area=%.2f", name(), area());
  endfunction
endclass

class Circle extends Shape;
  real radius;
  function new(real r); radius = r; endfunction
  virtual function real area();
    return 3.14159 * radius * radius;
  endfunction
  virtual function string name(); return "Circle"; endfunction
endclass

class Rectangle extends Shape;
  real w, h;
  function new(real width, real height); w = width; h = height; endfunction
  virtual function real area(); return w * h; endfunction
  virtual function string name(); return "Rectangle"; endfunction
endclass

module tb;
  int fails = 0;

  initial begin
    Shape shapes[];
    shapes = new[2];
    begin
      automatic Circle c = new(5.0);
      automatic Rectangle r = new(4.0, 3.0);
      shapes[0] = c;
      shapes[1] = r;
    end

    // Verify Circle
    begin
      real a;
      a = shapes[0].area();
      if (a < 78.53 || a > 78.54) begin
        $display("TEST FAIL: circle area expected ~78.54, got %f", a); fails++;
      end
      if (shapes[0].name() != "Circle") begin
        $display("TEST FAIL: name expected 'Circle', got '%s'", shapes[0].name()); fails++;
      end
    end

    // Verify Rectangle
    begin
      real a;
      a = shapes[1].area();
      if (a != 12.0) begin
        $display("TEST FAIL: rectangle area expected 12.0, got %f", a); fails++;
      end
      if (shapes[1].name() != "Rectangle") begin
        $display("TEST FAIL: name expected 'Rectangle', got '%s'", shapes[1].name()); fails++;
      end
    end

    // Verify describe() uses virtual dispatch
    begin
      string d;
      d = shapes[1].describe();
      if (d.substr(0, 8) != "Rectangle") begin
        $display("TEST FAIL: describe() expected 'Rectangle: ...', got '%s'", d); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule

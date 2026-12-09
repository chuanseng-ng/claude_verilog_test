import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def t(dut):
    """Drive a top-level 1D and 2D-packed input with the same bytes through VPI; 2D element selects must behave."""
    dut.a1.value = 0x04030201
    dut.a2.value = 0x04030201
    await Timer(1, "ns")
    bad = 0
    for n in ("y1", "y2", "y3"):
        v = int(getattr(dut, n).value)
        dut._log.info("%s = 0x%08x (expect 0x05040302)", n, v)
        bad += v != 0x05040302
    assert bad == 0, "%d of 3 outputs wrong" % bad

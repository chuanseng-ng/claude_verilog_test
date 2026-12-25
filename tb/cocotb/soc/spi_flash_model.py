"""
spi_flash_model.py -- a serial NOR flash on the SoC SPI pins, for the boot ROM tests.

SPI mode 0, one data lane. Commands: 0x03 READ (24-bit address), 0x05 read status, 0xAB release from
power-down, 0xE9 exit 4-byte address mode, 0xFF 0xFF leave continuous-read mode. States that a real
part can be in after a warm reset are options: deep power-down, write in progress, continuous read
and 4-byte address mode. The model records what the loader did, and it checks the SPI mode and the
SCLK half-period.
"""

from __future__ import annotations

import cocotb
from cocotb.triggers import Edge, FallingEdge, First, RisingEdge
from cocotb.utils import get_sim_time


class SpiFlash:
    def __init__(
        self,
        dut,
        contents,
        *,
        clk_period_ns: int,
        absent_level: int | None = None,
        asleep: bool = False,
        continuous: bool = False,
        four_byte: bool = False,
        busy_cycles: int = 0,
    ):
        """`contents` is {address: bytes}, or a function of the read number that returns one.

        `absent_level` 0 or 1 models a board with no flash: MISO stays at that level.
        """
        self.dut = dut
        self.contents = contents
        self.period = clk_period_ns
        self.absent_level = absent_level
        self.asleep = asleep
        self.continuous = continuous
        self.four_byte = four_byte
        self.busy_until = get_sim_time("ns") + busy_cycles * clk_period_ns
        self.stuck_busy = busy_cycles < 0
        self.commands: list[int] = []  # first byte of each chip-select frame
        self.reads: list[list[int]] = []  # [address, data bytes clocked out]
        self.min_half_cycles = 10**9
        self.wake_gap_cycles: int | None = None
        self._t_wake: float | None = None
        dut.spi_miso_i.value = absent_level if absent_level is not None else 1
        self.task = cocotb.start_soon(self._run())

    def kill(self) -> None:
        self.task.kill()

    def _busy(self) -> bool:
        return self.stuck_busy or get_sim_time("ns") < self.busy_until

    def _byte_at(self, address: int, index: int) -> int:
        image = self.contents(index) if callable(self.contents) else self.contents
        for base, data in image.items():
            if base <= address < base + len(data):
                return data[address - base]
        return 0xFF  # erased

    async def _run(self):
        d = self.dut
        while True:
            await FallingEdge(d.spi_cs_n_o)
            assert int(d.spi_sclk_o.value) == 0, "SCLK must idle low (mode 0)"
            if self._t_wake is not None:
                self.wake_gap_cycles = int((get_sim_time("ns") - self._t_wake) / self.period)
                self._t_wake = None
            await self._frame()

    async def _frame(self):
        d = self.dut
        cs_rise = RisingEdge(d.spi_cs_n_o)
        nbits, shift, rx, out, read = 0, 0, [], None, None
        t_edge = None
        while True:
            fired = await First(Edge(d.spi_sclk_o), cs_rise)
            if fired is cs_rise:
                break
            now = get_sim_time("ns")
            if t_edge is not None:
                half = int((now - t_edge) / self.period)
                self.min_half_cycles = min(self.min_half_cycles, half)
            t_edge = now
            if int(d.spi_sclk_o.value):  # rising: the flash samples MOSI
                shift = ((shift << 1) | int(d.spi_mosi_o.value)) & 0xFF
                nbits += 1
                if nbits % 8 == 0:
                    rx.append(shift)
                    if len(rx) == 1:
                        self.commands.append(shift)
                    out, read = self._next_out(rx, read)
            elif out is not None and self.absent_level is None:  # falling: the flash shifts out
                d.spi_miso_i.value = (out >> (7 - nbits % 8)) & 1
        if read is not None:
            self.reads[read][1] = len(rx) - 1 - (4 if self.four_byte else 3)  # bytes clocked
        self._end_of_frame(rx)
        if self.absent_level is None:
            d.spi_miso_i.value = 1  # released: the pull-up holds MISO

    def _next_out(self, rx, read):
        """Return the byte to shift out in the next 8 clocks, or None (MISO released)."""
        cmd = rx[0]
        if self.absent_level is not None or self.asleep or self.continuous:
            out = None
        elif cmd == 0x05:
            out = 0x03 if self._busy() else 0x00
        elif cmd == 0x03 and not self._busy():
            nadr = 4 if self.four_byte else 3
            if len(rx) < 1 + nadr:
                return None, read
            if read is None:
                read = len(self.reads)
                self.reads.append([int.from_bytes(bytes(rx[1 : 1 + nadr]), "big"), 0])
            address, count = self.reads[read]
            out = self._byte_at(address + count, read)
            self.reads[read][1] = count + 1  # a byte prepared, maybe never clocked
            return out, read
        else:
            out = None
        if out is None:
            self.dut.spi_miso_i.value = 1 if self.absent_level is None else self.absent_level
        return out, read

    def _end_of_frame(self, rx) -> None:
        if not rx:
            return
        if self.continuous:
            if len(rx) >= 2 and all(b == 0xFF for b in rx):
                self.continuous = False
        elif rx == [0xAB]:
            self.asleep = False
            self._t_wake = get_sim_time("ns")
        elif rx == [0xE9] and not self.asleep:
            self.four_byte = False

    def bytes_read(self) -> list[int]:
        """Data bytes clocked out by each READ."""
        return [count for _, count in self.reads]

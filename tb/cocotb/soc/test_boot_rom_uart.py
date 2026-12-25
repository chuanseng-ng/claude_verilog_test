"""
test_boot_rom_uart.py -- the UART protocol suite of test_uart_boot.py on the ASIC boot ROM image.

The UART strap is set, the image of sw/bootrom is loaded and the UART runs at the divisor that the
image programs. The auto-boot run test is left out: the image has no auto-boot. The suite is slow
and is not part of the SoC regression.

Doc: um:guide:key-documentation
"""

import test_uart_boot as ub
from test_boot_rom_flash import STRAP_UART
from test_boot_rom_image import ASIC_DIV, HEX
from test_uart_boot import (  # noqa: F401  (cocotb collects the tests of this module)
    test_autoboot_refuses_empty_sram_and_stays_serviceable,
    test_bad_crc_is_nakked_and_memory_untouched,
    test_banner_and_info_default_115200_at_50mhz,
    test_banner_and_info_sim_divisor,
    test_line_noise_before_sof_is_ignored,
    test_load_verify_8n1_back_to_back,
    test_load_verify_jump_and_run,
    test_oversized_length_nak_then_resync,
    test_refusals_nak_with_the_right_code,
    test_table_sum_is_independent,
    test_truncated_frame_times_out_and_recovers,
)

_setup = ub.setup


async def _setup_asic(dut, hexname: str, div: int = ASIC_DIV, sram_image: bytes = b""):
    dut.gpio_in_i.value = STRAP_UART
    return await _setup(dut, str(HEX), div=ASIC_DIV, sram_image=sram_image)


ub.setup = _setup_asic
ub.IDLE_CYCLES_SIM = 800_000  # 20 ms at 40 MHz, the idle timeout of the image

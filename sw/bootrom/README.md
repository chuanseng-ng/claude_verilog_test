# sw/bootrom -- boot ROM image of the ASIC SoC

The image of the 4 KB boot ROM for an ASIC harden. The FPGA prototype does not use it
(`fpga/nexys_video/boot_uart.hex`).

| Stage | Source |
| ----- | ------ |
| AES-128 known-answer self-test | `selftest.S` |
| Boot from SPI flash | `flashboot.S` |
| UART loader (recovery) | `sw/bootloader`, sources unchanged, `asic40` parameters |

## Boot order

1. `gpio_in_i[31:20] = 0xA5C`: self-test, then the UART loader.
2. `gpio_in_i[31:20] = 0x5A3`: the UART loader. The flash is not touched.
3. Else: the flash. Slot A (address 0), then slot B (0x10000), then both once more.
4. No good slot: the UART loader.

Each strap is read twice. `0x5A3` is the complement of `0xA5C` (all 12 bits differ), and neither is
all ones or all zeros. `gpio_in_i[19:0]` do not matter. Hold a strap from before reset release.

## Self-test pins

| Pin | Meaning |
| --- | ------- |
| `gpio_out_o[15:0]` | one half of a `DOUT` word |
| `gpio_out_o[16]` | strobe: changes with each new data value |
| `gpio_out_o[17]` | done |
| `gpio_out_o[18]` | pass (valid with done) |
| `gpio_oe_o[18:0]` | 1 from the start of the test; stays 1 |

24 data values: 3 vectors x 4 words (`DOUT0` first) x 2 halves (bits `[31:16]` first). Then one more
change sets done (and pass). The values are in
`tb/cocotb/soc/test_boot_rom_image.py::expected_pins`. A timed-out poll ends the test without pass
and shows no further data. `KEY` is 0 afterwards and `key_valid` stays 1.

| # | Key | Plaintext | Ciphertext |
| - | --- | --------- | ---------- |
| 1 | `2b7e151628aed2a6abf7158809cf4f3c` | `3243f6a8885a308d313198a2e0370734` | `3925841d02dc09fbdc118597196a0b32` (FIPS-197 App. B) |
| 2 | complement of 1 | complement of 1 | `fa08573d86e009c45abfebb90ea1e72d` |
| 3 | zero | zero | `66e94bd4ef8a2c3b884cfa59ca342b2e` |

## Flash image

| Offset | Field |
| ------ | ----- |
| 0 | magic `SFB1` |
| 4 | version, 1 |
| 8 | load address: word-aligned, in 0x2000 .. 0x2FFF |
| 12 | length in bytes: 4 .. 0x3000 - load |
| 16 | entry: word-aligned, inside the program |
| 20 | CRC-32 (as `zlib.crc32`) over bytes 0..19 and the program |
| 24 | the program |

All fields are little-endian. The largest program is 4096 bytes, the whole SRAM.

```bash
python3 tools/fw/flash_image.py app.elf -o app.flash        # one slot, write at flash address 0
python3 tools/fw/flash_image.py app.elf --ab -o app.flash   # both slots
```

The program starts with no stack, no UART set-up and unknown register values. The SPI block is in
its reset state, the flash is awake and in 3-byte address mode. To load more data at run time, set
`SPI_CLK_DIV` to 7 or more, enable the block, assert `SPI_CS_CTRL`, send `0x03` and the 24-bit
address, and read one byte for each byte sent.

To update without a gap: slot B holds the old good image while you write slot A. Write slot B only
after slot A has booted.

## Board wiring

| SoC pin | Flash pin |
| ------- | --------- |
| `spi_cs_n_o` | `/CS`, with a 10 k pull-up |
| `spi_sclk_o` | `CLK` |
| `spi_mosi_o` | `DI` (IO0) |
| `spi_miso_i` | `DO` (IO1), with a 10 k pull-up |
| -- | `/WP` (IO2) and `/HOLD` (IO3): pull-up to the supply |

A watchdog bite does not restart the CPU: `soc_top` holds it in reset until `rst_n`. For recovery
without a person, feed `wdt_rst_req_o` to a reset supervisor that drives `rst_n_i` with a pulse.

## Build and check

```bash
nix develop <repo>#bench --command make -C sw/bootrom prebuilt   # rebuild prebuilt/ and manifest
nix develop <repo>#bench --command make -C sw/bootrom check      # prebuilt/ == fresh build?
python3 tools/fw/boot_rom_image.py check                         # no toolchain needed
make -C tb/cocotb/soc soc_boot_rom soc_boot_rom_flash            # RTL SoC simulation
make -C tb/cocotb/soc soc_boot_rom_uart                          # UART protocol suite, slow
```

`prebuilt/boot_rom.hex` is the `$readmemh` image: 1024 lines, one 32-bit little-endian word each,
word *i* at `0x1000 + 4i`, unused words zero. `prebuilt/boot_rom.dis` is its listing.

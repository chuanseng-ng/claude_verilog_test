# sw/bootrom -- boot ROM image of the ASIC SoC

The image of the 4 KB boot ROM for an ASIC harden: an AES-128 known-answer self-test (`selftest.S`)
in front of the UART bootloader of `sw/bootloader` (sources unchanged, `asic40` parameters).
The FPGA prototype does not use it (`fpga/nexys_video/boot_uart.hex`).

## Start and pins

Reset with `gpio_in_i[31:20] = 0xA5C` runs the test, then the bootloader. Any other value runs the
bootloader at once and touches no peripheral. `gpio_in_i[19:0]` do not matter. Hold the strap from
before reset release until `done`.

| Pin | Meaning |
| --- | ------- |
| `gpio_out_o[15:0]` | one half of a `DOUT` word |
| `gpio_out_o[16]` | strobe: changes with each new data value |
| `gpio_out_o[17]` | done |
| `gpio_out_o[18]` | pass (valid with done) |
| `gpio_oe_o[18:0]` | 1 from the start of the test; stays 1 |

24 data values: 3 vectors x 4 words (`DOUT0` first) x 2 halves (bits `[31:16]` first). The strobe is
1 with the first value and 0 with the last one. Then one more change sets done (and pass); data and
strobe stay. The values are in `tb/cocotb/soc/test_boot_rom_image.py::expected_pins`.
If a poll of `STATUS` times out, the test stops showing data, wipes the key and sets done without
pass, so the pins never show a `DOUT` word of an earlier user.

| # | Key | Plaintext | Ciphertext |
| - | --- | --------- | ---------- |
| 1 | `2b7e151628aed2a6abf7158809cf4f3c` | `3243f6a8885a308d313198a2e0370734` | `3925841d02dc09fbdc118597196a0b32` (FIPS-197 App. B) |
| 2 | complement of 1 | complement of 1 | `fa08573d86e009c45abfebb90ea1e72d` |
| 3 | zero | zero | `66e94bd4ef8a2c3b884cfa59ca342b2e` |

## State after the test

`KEY` is 0 (and the round-key register follows it), `key_valid` stays 1, `CTRL` is 0 (ECB), `done`
is cleared. `DOUT` holds ciphertext 3. A program that uses AES must write all four `KEY` words.

## Build and check

```bash
nix develop <repo>#bench --command make -C sw/bootrom prebuilt   # rebuild prebuilt/ and manifest
nix develop <repo>#bench --command make -C sw/bootrom check      # prebuilt/ == fresh build?
python3 tools/fw/boot_rom_image.py check                         # no toolchain needed
make -C tb/cocotb/soc soc_boot_rom                               # RTL SoC simulation
```

`prebuilt/boot_rom.hex` is the `$readmemh` image: 1024 lines, one 32-bit little-endian word each,
word *i* at `0x1000 + 4i`, unused words zero. `prebuilt/boot_rom.dis` is its listing.

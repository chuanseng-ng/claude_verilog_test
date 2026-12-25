# Makefile -- boot ROM image of the ASIC SoC: AES self-test (selftest.S), SPI flash boot
# (flashboot.S) and UART bootloader.
#
#   nix develop <repo>#bench --command make -C sw/bootrom            # build build/boot_rom.bin
#   nix develop <repo>#bench --command make -C sw/bootrom prebuilt   # refresh prebuilt/ (committed)
#   nix develop <repo>#bench --command make -C sw/bootrom check      # prebuilt/ == fresh build?
#
# The bootloader sources are those of ../bootloader, unchanged. The parameters are its asic40
# variant. tools/fw/boot_rom_image.py writes the image and the manifest.

CROSS   ?= riscv32-none-elf-
CC      := $(CROSS)gcc
OBJCOPY := $(CROSS)objcopy
OBJDUMP := $(CROSS)objdump
NM      := $(CROSS)nm

BL      := ../bootloader
BUILD   := build
TOOL    := python3 ../../tools/fw/boot_rom_image.py

# Keep ARCH, CFLAGS and LDFLAGS the same as in $(BL)/Makefile.
ARCH    := -march=rv32i_zicsr -mabi=ilp32
CFLAGS  := $(ARCH) -Os -ffreestanding -nostdlib -fno-builtin -fno-tree-loop-distribute-patterns \
           -mno-relax -msmall-data-limit=0 -fno-pic -ffunction-sections -fdata-sections \
           -Wall -Wextra -Werror -I$(BL)
LDFLAGS := $(ARCH) -nostdlib -nostartfiles -Wl,--gc-sections

# Sky130 SoC: 40 MHz UART and CPU clock, 4 KB SRAM with the top 512 B for the bootloader.
DEFS      := -DBL_UART_CLK_HZ=40000000u -DBL_CPU_HZ=40000000u -DBL_SRAM_BYTES=4096u
RAM_BASE  := 0x2e00
RAM_BYTES := 512

.PHONY: all prebuilt check clean
.DELETE_ON_ERROR:
all: $(BUILD)/boot_rom.bin

$(BUILD)/bootloader.ld: $(BL)/bootloader.ld.in Makefile
	mkdir -p $(BUILD)
	sed -e 's/@RAM_BASE@/$(RAM_BASE)/' -e 's/@RAM_BYTES@/$(RAM_BYTES)/' $< > $@

# flashboot.S reads the CRC table of the bootloader, so that symbol is made global in the object.
$(BUILD)/uart_boot.o: $(BL)/uart_boot.c $(BL)/bl_config.h $(BL)/uart_boot_proto.h Makefile
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(DEFS) -c -o $@ $<
	$(OBJCOPY) --globalize-symbol=crc_nib $@

# selftest.S comes first: its .text.init is the reset address.
$(BUILD)/boot_rom.elf: selftest.S flashboot.S $(BL)/crt0.S $(BUILD)/uart_boot.o $(BUILD)/bootloader.ld
	$(CC) $(CFLAGS) $(DEFS) $(LDFLAGS) -Wl,-T,$(BUILD)/bootloader.ld -Wl,-Map,$(BUILD)/boot_rom.map \
	    -o $@ selftest.S flashboot.S $(BL)/crt0.S $(BUILD)/uart_boot.o
	$(NM) $@ | grep -q '^00001000 . _rom_entry$$'
	$(OBJDUMP) -d $@ > $(BUILD)/boot_rom.dis

$(BUILD)/boot_rom.bin: $(BUILD)/boot_rom.elf
	$(OBJCOPY) -O binary $< $@

prebuilt: all
	$(TOOL) write --bin $(BUILD)/boot_rom.bin --dis $(BUILD)/boot_rom.dis

check: all
	$(TOOL) verify --bin $(BUILD)/boot_rom.bin

clean:
	rm -rf $(BUILD)

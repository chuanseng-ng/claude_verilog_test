# flashboot.S -- boot ROM stage after the self-test strap: load a program from a serial NOR flash.
#
# Entry flash_boot (from selftest.S). gpio_in_i[31:20] == STRAP_UART on two reads goes to the UART
# loader (_start) at once. Else: wake the flash, try slot A then slot B, then repeat once. A good
# slot is jumped to. Each other result ends in the UART loader, with the SPI block in reset state.
# Flash header, 6 little-endian words, then the payload:
#   magic "SFB1", version 1, load address, length in bytes, entry, CRC-32 (as zlib.crc32) over the
#   first 5 words and the payload.
# Checks before the copy: load word-aligned in SRAM, 4 <= length <= SRAM_HI - load, entry
# word-aligned with entry .. entry + 3 inside the payload. The CRC is computed on the SRAM copy
# after a D-cache flush and invalidate. Unchecked data is never run.
# Registers only, no stack and no .bss: the program can use the whole SRAM.
# SPI: mode 0, SPI_CLK_DIV 7 (SCLK = fabric clock / 16), chip-select by software.
# The waits count mcycle and are sized for a CPU clock up to 100 MHz.
# Contract of the SPI block: see spi_controller. Doc: ds:mod:spi-controller

#define GPIO_BASE       0x2000A000
#define STRAP_UART      0x5A3        /* complement of the self-test strap */
#define STRAP_SHIFT     20

#define SPI_BASE        0x20003000
#define SPI_TX          0x00
#define SPI_RX          0x04
#define SPI_STATUS      0x08
#define SPI_CTRL        0x0C
#define SPI_CLK_DIV     0x10
#define SPI_CS          0x14
#define ST_IDLE_MASK    0x05         /* busy, tx_empty */
#define ST_IDLE         0x04
#define ST_RX_EMPTY     0x08
#define SPI_DIV         7
#define SPI_ENABLE      1

#define CMD_READ        0x03
#define CMD_RDSR        0x05
#define CMD_WAKE        0xAB
#define CMD_EXIT_4BYTE  0xE9
#define CMD_MODE_RESET  0xFF
#define SR_WIP          0x01
#define SR_NO_DEVICE    0xFF

#define PWR_CYCLES      40000        /* before the first command: flash power-up */
#define WAKE_CYCLES     10000        /* after 0xAB */
#define WIP_CYCLES      0x8000000    /* longest wait for a write or erase to end */
#define SPI_POLLS       1000         /* bound of each wait for the SPI block */

#define SRAM_LO         0x2000
#define SRAM_HI         0x3000
#define HDR_MAGIC       0x31424653   /* "SFB1" */
#define HDR_VERSION     1
#define SLOT_B          0x010000     /* slot A is at flash address 0 */
#define PASSES          2

# s0 SPI, s1 passes left, s2 slot address, s3 load, s4 length, s5 entry, s6 CRC of the header,
# s7 CRC accumulator, s8 pointer, s9 bytes left, s10 saved value, s11 CRC table.
# Links: ra for read_word, command and delay; t6 for xfer and crc_byte.

    .section .text.init, "ax"
    .global flash_boot
flash_boot:
    li      s0, GPIO_BASE
    li      t1, STRAP_UART
    lw      t0, 0(s0)
    srli    t0, t0, STRAP_SHIFT
    bne     t0, t1, 1f
    lw      t0, 0(s0)
    srli    t0, t0, STRAP_SHIFT
    beq     t0, t1, _start

    # The block can hold any state after a CPU-only reset: deselect, finish, empty the FIFOs.
1:  li      s0, SPI_BASE
    la      s11, crc_nib
    sw      zero, SPI_CTRL(s0)
    li      t0, 1
    sw      t0, SPI_CS(s0)
    li      t0, SPI_DIV
    sw      t0, SPI_CLK_DIV(s0)
    li      t0, SPI_ENABLE
    sw      t0, SPI_CTRL(s0)
    li      t5, SPI_POLLS
1:  lw      t0, SPI_STATUS(s0)
    andi    t0, t0, ST_IDLE_MASK
    li      t1, ST_IDLE
    beq     t0, t1, 2f
    addi    t5, t5, -1
    bnez    t5, 1b
    j       flash_give_up
2:  li      t5, 8
1:  lw      t0, SPI_RX(s0)               # a read pops; reading an empty FIFO is harmless
    addi    t5, t5, -1
    bnez    t5, 1b
    li      s1, PASSES

pass_loop:
    li      a0, PWR_CYCLES
    jal     ra, delay
    li      a2, CMD_MODE_RESET           # leave a continuous-read mode: 16 clocks of ones
    li      a3, 2
    jal     ra, command
    li      a2, CMD_WAKE                 # release from deep power-down
    li      a3, 1
    jal     ra, command
    li      a0, WAKE_CYCLES
    jal     ra, delay
    li      a2, CMD_EXIT_4BYTE           # READ below sends 3 address bytes
    li      a3, 1
    jal     ra, command

    # A warm reset can find the flash in a write or an erase. It ignores READ until that ends.
    csrr    s10, 0xB00
wip_loop:
    sw      zero, SPI_CS(s0)
    li      a0, CMD_RDSR
    jal     t6, xfer
    li      a0, 0
    jal     t6, xfer
    li      t0, 1
    sw      t0, SPI_CS(s0)
    li      t0, SR_NO_DEVICE             # MISO pulled up: no flash, go on to the header check
    beq     a0, t0, wip_done
    andi    a0, a0, SR_WIP
    beqz    a0, wip_done
    csrr    t0, 0xB00
    sub     t0, t0, s10
    li      t1, WIP_CYCLES
    bltu    t0, t1, wip_loop
    j       flash_give_up

wip_done:
    li      s2, 0
slot_loop:
    sw      zero, SPI_CS(s0)
    li      a0, CMD_READ
    jal     t6, xfer
    srli    a0, s2, 16
    jal     t6, xfer
    li      a0, 0                        # the two low address bytes of a slot are 0
    jal     t6, xfer
    li      a0, 0
    jal     t6, xfer

    li      s7, -1
    jal     ra, read_word
    li      t0, HDR_MAGIC
    bne     a1, t0, slot_fail
    jal     ra, read_word
    li      t0, HDR_VERSION
    bne     a1, t0, slot_fail
    jal     ra, read_word
    mv      s3, a1
    jal     ra, read_word
    mv      s4, a1
    jal     ra, read_word
    mv      s5, a1
    mv      s10, s7                      # the CRC field itself is not part of the CRC
    jal     ra, read_word
    mv      s6, a1
    mv      s7, s10

    andi    t0, s3, 3
    bnez    t0, slot_fail
    li      t0, SRAM_LO
    bltu    s3, t0, slot_fail
    li      t1, SRAM_HI
    bgeu    s3, t1, slot_fail
    sub     t1, t1, s3                   # room, 1 .. 4096: no wrap
    bltu    t1, s4, slot_fail
    li      t0, 4
    bltu    s4, t0, slot_fail
    andi    t0, s5, 3
    bnez    t0, slot_fail
    sub     t0, s5, s3                   # an entry below load wraps to a large value
    addi    t1, s4, -4
    bltu    t1, t0, slot_fail

    # Copy. One byte more than the one being read is queued, so SCLK does not wait for the CPU.
    mv      s8, s3
    mv      s9, s4
    sw      zero, SPI_TX(s0)
copy_loop:
    li      t0, 1
    beq     s9, t0, 1f
    sw      zero, SPI_TX(s0)
1:  jal     t6, receive
    sb      a0, 0(s8)
    addi    s8, s8, 1
    addi    s9, s9, -1
    bnez    s9, copy_loop
    li      t0, 1
    sw      t0, SPI_CS(s0)

    # Write the copy back and drop the D-cache, so the CRC reads the SRAM.
    fence
    csrw    0x7C0, x0                    # dcache_flush
    li      t0, 2048
1:  addi    t0, t0, -1
    bnez    t0, 1b
    csrw    0x7C1, x0                    # dcache_inval: every line is clean now
    li      t0, 512
1:  addi    t0, t0, -1
    bnez    t0, 1b

    mv      s8, s3
    mv      s9, s4
1:  lbu     a1, 0(s8)
    jal     t6, crc_byte
    addi    s8, s8, 1
    addi    s9, s9, -1
    bnez    s9, 1b
    not     s7, s7
    bne     s7, s6, slot_fail

    jal     ra, spi_off
    .word   0x0000100F                   # FENCE.I
    jr      s5

slot_fail:
    li      t0, 1
    sw      t0, SPI_CS(s0)
    li      t0, SLOT_B
    beq     s2, t0, 1f
    mv      s2, t0
    j       slot_loop
1:  addi    s1, s1, -1
    bnez    s1, pass_loop

flash_give_up:
    jal     ra, spi_off
    j       _start

spi_off:                                  # reset values: disabled, divisor 0, deselected
    sw      zero, SPI_CTRL(s0)
    sw      zero, SPI_CLK_DIV(s0)
    li      t0, 1
    sw      t0, SPI_CS(s0)
    ret

delay:                                    # a0 = cycles
    csrr    t0, 0xB00
1:  csrr    t1, 0xB00
    sub     t1, t1, t0
    bltu    t1, a0, 1b
    ret

command:                                  # a2 = byte, a3 = times, in one chip-select
    sw      zero, SPI_CS(s0)
1:  mv      a0, a2
    jal     t6, xfer
    addi    a3, a3, -1
    bnez    a3, 1b
    li      t0, 1
    sw      t0, SPI_CS(s0)
    ret

xfer:                                     # send a0, return the received byte in a0
    sw      a0, SPI_TX(s0)
receive:
    li      t5, SPI_POLLS
1:  lw      t0, SPI_STATUS(s0)
    andi    t0, t0, ST_RX_EMPTY
    beqz    t0, 2f
    addi    t5, t5, -1
    bnez    t5, 1b
    j       flash_give_up
2:  lw      a0, SPI_RX(s0)
    jr      t6

read_word:                                # a1 = next 4 bytes, little-endian; adds them to the CRC
    li      a2, 0
    li      a3, 0
1:  li      a0, 0
    jal     t6, xfer
    mv      a1, a0
    sll     t0, a0, a3
    or      a2, a2, t0
    jal     t6, crc_byte
    addi    a3, a3, 8
    li      t0, 32
    bne     a3, t0, 1b
    mv      a1, a2
    ret

crc_byte:                                 # add a1 to s7, two steps of the bootloader's table
    xor     s7, s7, a1
    .rept   2
    andi    t0, s7, 15
    slli    t0, t0, 2
    add     t0, t0, s11
    lw      t0, 0(t0)
    srli    s7, s7, 4
    xor     s7, s7, t0
    .endr
    jr      t6

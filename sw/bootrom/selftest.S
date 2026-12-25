# selftest.S -- boot ROM entry of the ASIC image: strap check, AES-128 known-answer self-test, then
# the UART bootloader (_start of sw/bootloader/crt0.S). Without the strap: flash_boot (flashboot.S).
#
# Link this file BEFORE flashboot.S and crt0.S: its .text.init must land at RESET_PC 0x0000_1000.
# Start: gpio_in_i[31:20] == STRAP_MAGIC on two reads. Else the code jumps to flash_boot at once
#   and writes no register of a peripheral.
# Pins (gpio_oe_o[18:0] = 1):
#   [15:0] data   one half of a DOUT word, DOUT0[31:16] first
#   [16]   strobe changes with each new data value
#   [17]   done   1 after the last data value and after the key wipe
#   [18]   pass   valid with done: every ciphertext word matched and no poll timed out
# A poll that times out ends the test: no more data, done = 1, pass = 0.
# The test reads no key: KEY reads 0 and all keys are public constants. It ends with KEY = 0 and it
# leaves key_valid = 1, so a later user must write all four KEY words.
# Registers only, no RAM: the test does not depend on the SRAM.
# Contract of the block: see crypto_accel. Doc: ds:mod:crypto-accel

#define GPIO_BASE     0x2000A000
#define GPIO_DATA_IN  0x00
#define GPIO_DATA_OUT 0x04
#define GPIO_DIR      0x08

#define AES_BASE      0x2000F000
#define AES_CTRL      0x00
#define AES_STATUS    0x04
#define AES_KEY0      0x08
#define AES_DIN0      0x28
#define AES_DOUT0     0x38
#define AES_IRQ_CLR   0x6C
#define AES_START_ECB 4          /* CTRL: mode 0 (ECB), start */
#define AES_ST_BUSY   1
#define AES_ST_DONE   2

#define STRAP_MAGIC   0xA5C
#define STRAP_SHIFT   20
#define PIN_OE        0x7FFFF
#define PIN_STROBE    0x10000
#define PIN_DONE      0x20000
#define PIN_PASS_SHIFT 18
#define POLL_LIMIT    256
#define VEC_BYTES     48         /* key[4], din[4], expected[4] */

# s0 GPIO, s1 AES, s2 failure flags (0 = pass), s3 vector, s4 end of table, s5 strobe mask,
# s6 strobe level, s7 DOUT byte offset, a0 last value on the pins.

    .section .text.init, "ax"
    .global _rom_entry
_rom_entry:
    li      s0, GPIO_BASE
    li      t1, STRAP_MAGIC
    lw      t0, GPIO_DATA_IN(s0)
    srli    t0, t0, STRAP_SHIFT
    bne     t0, t1, flash_boot
    lw      t0, GPIO_DATA_IN(s0)          # second read: an unstable pin does not start the test
    srli    t0, t0, STRAP_SHIFT
    bne     t0, t1, flash_boot

    sw      zero, GPIO_DATA_OUT(s0)
    li      t0, PIN_OE
    sw      t0, GPIO_DIR(s0)
    li      s1, AES_BASE
    li      s2, 0
    li      a0, 0

    # A CPU-only reset can leave the block busy. KEY, DIN and START are refused while it is.
    li      t1, POLL_LIMIT
1:  lw      t0, AES_STATUS(s1)
    andi    t0, t0, AES_ST_BUSY
    beqz    t0, 2f
    addi    t1, t1, -1
    bnez    t1, 1b
    j       poll_timeout
2:  sw      zero, AES_CTRL(s1)            # ECB, in a transfer before START
    li      t0, 3
    sw      t0, AES_IRQ_CLR(s1)

    la      s3, selftest_vectors
    la      s4, selftest_vectors_end
    li      s5, PIN_STROBE
    li      s6, 0

vector_loop:
    lw      t0, 0(s3)
    lw      t1, 4(s3)
    lw      t2, 8(s3)
    lw      t3, 12(s3)
    sw      t0, AES_KEY0+0(s1)
    sw      t1, AES_KEY0+4(s1)
    sw      t2, AES_KEY0+8(s1)
    sw      t3, AES_KEY0+12(s1)
    lw      t0, 16(s3)
    lw      t1, 20(s3)
    lw      t2, 24(s3)
    lw      t3, 28(s3)
    sw      t0, AES_DIN0+0(s1)            # DIN is one shift register: order matters, B0 first
    sw      t1, AES_DIN0+4(s1)
    sw      t2, AES_DIN0+8(s1)
    sw      t3, AES_DIN0+12(s1)
    li      t0, AES_START_ECB
    sw      t0, AES_CTRL(s1)

    li      t1, POLL_LIMIT
1:  lw      t0, AES_STATUS(s1)
    andi    t0, t0, AES_ST_DONE
    bnez    t0, 2f
    addi    t1, t1, -1
    bnez    t1, 1b
    j       poll_timeout                  # show no DOUT word that this test did not compute
2:  li      t0, 1
    sw      t0, AES_IRQ_CLR(s1)

    li      s7, 0
word_loop:
    add     t0, s1, s7
    lw      a1, AES_DOUT0(t0)
    add     t0, s3, s7
    lw      t1, 32(t0)
    xor     t1, t1, a1
    or      s2, s2, t1
    srli    a0, a1, 16
    jal     ra, show
    slli    a0, a1, 16
    srli    a0, a0, 16
    jal     ra, show
    addi    s7, s7, 4
    li      t0, 16
    bne     s7, t0, word_loop

    addi    s3, s3, VEC_BYTES
    bne     s3, s4, vector_loop
    j       finish

poll_timeout:
    li      s2, 1
finish:
    # Wipe the key shadow. The idle AES core copies it into its round-key register.
    sw      zero, AES_KEY0+0(s1)
    sw      zero, AES_KEY0+4(s1)
    sw      zero, AES_KEY0+8(s1)
    sw      zero, AES_KEY0+12(s1)

    seqz    t0, s2                        # done and pass, data and strobe unchanged
    slli    t0, t0, PIN_PASS_SHIFT
    or      a0, a0, t0
    li      t0, PIN_DONE
    or      a0, a0, t0
    sw      a0, GPIO_DATA_OUT(s0)
    j       _start

show:                                     # a0 = 16 data bits; adds the toggled strobe
    xor     s6, s6, s5
    or      a0, a0, s6
    sw      a0, GPIO_DATA_OUT(s0)
    ret

# Vector table: register words, first word = bits [127:96].
# 1: FIPS-197 Appendix B. 2: bitwise complement of key and plaintext of 1, so each key bit and each
#    round-key bit takes both values. 3: all-zero key and block; it leaves a zero key.
    .section .rodata.selftest, "a"
    .balign 4
    .global selftest_vectors
selftest_vectors:
    .word 0x2b7e1516, 0x28aed2a6, 0xabf71588, 0x09cf4f3c   /* key */
    .word 0x3243f6a8, 0x885a308d, 0x313198a2, 0xe0370734   /* din */
    .word 0x3925841d, 0x02dc09fb, 0xdc118597, 0x196a0b32   /* expected */

    .word 0xd481eae9, 0xd7512d59, 0x5408ea77, 0xf630b0c3   /* key */
    .word 0xcdbc0957, 0x77a5cf72, 0xcece675d, 0x1fc8f8cb   /* din */
    .word 0xfa08573d, 0x86e009c4, 0x5abfebb9, 0x0ea1e72d   /* expected */

    .word 0x00000000, 0x00000000, 0x00000000, 0x00000000   /* key */
    .word 0x00000000, 0x00000000, 0x00000000, 0x00000000   /* din */
    .word 0x66e94bd4, 0xef8a2c3b, 0x884cfa59, 0xca342b2e   /* expected */
    .global selftest_vectors_end
selftest_vectors_end:

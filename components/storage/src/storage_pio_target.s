# SPDX-License-Identifier: Apache-2.0
# [The scalar calling convention](../../../docs/implementation/contracts/purecap-abi.md#1-the-register-file-and-its-roles)
# governs the C stage calls. storage_pio.c checks the request and frame layout.
.text
vos_storage_pio_bind_mmio:
    mv x15, x14
    mv x14, x13
    mv x13, x12
    cmove c12, c11
    cmove c11, c10
    li x5, 1
    j storage_pio_enter

vos_storage_pio_read:
    mv x16, x13
    cmove c15, c12
    cmove c14, cnull
    mv x13, x11
    li x12, 1
    j storage_pio_command

vos_storage_pio_write:
    mv x16, x13
    cmove c15, cnull
    cmove c14, c12
    mv x13, x11
    li x12, 2
    j storage_pio_command

vos_storage_pio_flush:
    li x16, 0
    cmove c15, cnull
    cmove c14, cnull
    li x13, 0
    li x12, 3

storage_pio_command:
    cmove c11, c10
    li x5, 0
storage_pio_enter:
    cmove c6, c2
    cincoffsetimm c2, c2, -272
    sc c1, 256(c2)
    sc c6, 264(c2)
    cmove c10, c2
    beqz x5, storage_pio_begin_command
    call vos_storage_pio_begin_bind
    j storage_pio_effect
storage_pio_begin_command:
    call vos_storage_pio_begin_command

storage_pio_effect:
    beqz x10, storage_pio_return
    lc c5, 0(c2)
    ld x6, 8(c2)
    slli x6, x6, 3
    cincoffset c5, c5, x6
    li x6, 1
    beq x10, x6, storage_pio_load
    ld x12, 16(c2)
    fence iorw, iorw
    sd x12, 0(c5)
    fence iorw, iorw
    li x12, 0
    j storage_pio_commit
storage_pio_load:
    fence iorw, iorw
    ld x12, 0(c5)
    fence iorw, iorw
storage_pio_commit:
    cmove c10, c2
    li x11, 1
    call vos_storage_pio_commit_effect
    j storage_pio_effect

storage_pio_return:
    lw x10, 24(c2)
    lc c1, 256(c2)
    lc c2, 264(c2)
    ret

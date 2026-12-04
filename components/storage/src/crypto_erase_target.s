# SPDX-License-Identifier: Apache-2.0
# Internal scalar ABI. c10 identifies the core and x11 selects a slot for lock.
# Both entries return 1 after complete erasure or 0 without erasing an absent
# extent. The selector supplies the offset and exact target C byte count.
.text
.globl vos_crypto_target_lock_domain
vos_crypto_target_lock_domain:
    li x12, 0
    j vos_crypto_target_erase

.globl vos_crypto_target_erase_all
vos_crypto_target_erase_all:
    li x11, 0
    li x12, 1
vos_crypto_target_erase:
    cgettag x5, c10
    beqz x5, vos_crypto_target_erase_absent
    cmove c5, c2
    cincoffsetimm c2, c2, -32
    sc c1, 0(c2)
    sc c5, 8(c2)
    sc c10, 16(c2)
    mv x10, x11
    mv x11, x12
    cincoffsetimm c12, c2, 24
    call vos_crypto_target_erase_extent
    mv x11, x10
    beqz x11, vos_crypto_target_erase_refused
    lc c10, 16(c2)
    ld x6, 24(c2)
    cincoffset c10, c10, x6
    cgetaddr x6, c10
    csetbounds c10, c10, x11
    cgettag x5, c10
    beqz x5, vos_crypto_target_erase_refused
    cgetbase x7, c10
    bne x6, x7, vos_crypto_target_erase_refused
    cgetlen x7, c10
    bne x11, x7, vos_crypto_target_erase_refused
vos_crypto_target_erase_byte:
    sb x0, 0(c10)
    addi x11, x11, -1
    beqz x11, vos_crypto_target_erase_done
    cincoffsetimm c10, c10, 1
    j vos_crypto_target_erase_byte
vos_crypto_target_erase_done:
    li x10, 1
    j vos_crypto_target_erase_return
vos_crypto_target_erase_refused:
    li x10, 0
vos_crypto_target_erase_return:
    lc c1, 0(c2)
    lc c2, 8(c2)
    ret
vos_crypto_target_erase_absent:
    li x10, 0
    ret

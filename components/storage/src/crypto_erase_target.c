// SPDX-License-Identifier: Apache-2.0
#include "vos_crypto_erase.h"

/* Return geometry from the target's actual C layout. The caller owns the core. */
size_t vos_crypto_target_erase_extent(uint32_t slot, uint32_t erase_all, size_t *offset)
{
    const size_t base = offsetof(struct vos_crypto_core, domains);
    if (erase_all == 1u) {
        *offset = base;
        return VOS_CRYPTO_MAX_DOMAINS * sizeof(struct vos_crypto_domain_slot);
    }
    if (!crypto_slot_exists(slot)) {
        return 0u;
    }
    *offset = base + slot * sizeof(struct vos_crypto_domain_slot);
    return sizeof(struct vos_crypto_domain_slot);
}

// SPDX-License-Identifier: Apache-2.0
#include "vos_crypto_erase.h"

struct crypto_erase_range {
    size_t offset;
    size_t core_bytes;
};

/* [The scalar erase adapter](crypto_erase_target.s) loads these fields. */
_Static_assert(offsetof(struct crypto_erase_range, offset) == 0u, "erase offset");
_Static_assert(offsetof(struct crypto_erase_range, core_bytes) == 8u, "core extent offset");
_Static_assert(sizeof(struct crypto_erase_range) == 16u, "erase range extent");

size_t vos_crypto_target_erase_extent(uint32_t slot, uint32_t erase_all,
                                      struct crypto_erase_range *range)
{
    const size_t base = offsetof(struct vos_crypto_core, domains);
    if (erase_all == 1u) {
        range->offset = base;
        range->core_bytes = sizeof(struct vos_crypto_core);
        return VOS_CRYPTO_MAX_DOMAINS * sizeof(struct vos_crypto_domain_slot);
    }
    if (!crypto_slot_exists(slot)) {
        return 0u;
    }
    range->offset = base + slot * sizeof(struct vos_crypto_domain_slot);
    range->core_bytes = sizeof(struct vos_crypto_core);
    return sizeof(struct vos_crypto_domain_slot);
}

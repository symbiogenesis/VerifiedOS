// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_CRYPTO_ERASE_H
#define VOS_CRYPTO_ERASE_H

#include "vos_crypto_core.h"

static inline int crypto_slot_exists(uint32_t slot)
{
    return slot < VOS_CRYPTO_MAX_DOMAINS;
}

#endif

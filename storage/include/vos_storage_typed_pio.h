// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_STORAGE_TYPED_PIO_H
#define VOS_STORAGE_TYPED_PIO_H

#include "vos_storage_pio.h"
#include "vos_storage_publish.h"

/* One serialized device owner supplies the bound PIO device, immutable
 * profile and disjoint work buffers. Keep the binding fields fixed and the
 * buffers alive while the recovered store is in use. The mutable
 * extent backing is initialized by reopen. The owner may stage ciphertext in
 * space disjoint from every still-reachable extent before publication. */
struct vos_storage_typed_pio {
    struct vos_storage_pio_device *device;
    const struct vos_storage_typed_device_profile *profile;
    uint32_t store_index;
    uint8_t *snapshot;
    uint8_t *encoding;
    size_t volume_bytes;
    uint8_t *extent_backing;
    size_t extent_length;
};

/* Recover only the selected volume through PIO reads and attach its ordered
 * persistence callback. Failure leaves the store closed and buffers may change.
 * After any persistence failure discard the store and reopen from the device.
 * The PIO owner's reset and rebind obligations continue to apply. */
int vos_storage_typed_open_pio(
    struct vos_storage_typed_pio *pio, struct vos_storage_typed_medium *medium,
    struct vos_storage_typed_store *store, struct vos_crypto_core *crypto,
    uint32_t crypto_slot);

#endif

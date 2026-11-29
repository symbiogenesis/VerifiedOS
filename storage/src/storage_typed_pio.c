// SPDX-License-Identifier: Apache-2.0
#include "vos_storage_typed_pio.h"

#include "vos_storage_wire.h"

static int write_span(
    struct vos_storage_typed_pio *pio, uint64_t first_block,
    struct vos_storage_typed_device_span span)
{
    const size_t block_bytes = pio->profile->block_bytes;
    for (size_t i = 0u; i < span.block_count; ++i) {
        const size_t block = span.first_block + i;
        uint8_t *prior = pio->snapshot + block * block_bytes;
        const uint8_t *next = pio->encoding + block * block_bytes;
        if (!equal_bytes_ct(prior, next, block_bytes)) {
            if (vos_storage_pio_write(pio->device, first_block + block, next, block_bytes) !=
                VOS_STORAGE_PIO_OK) {
                return 0;
            }
            copy_bytes(prior, next, block_bytes);
        }
    }
    return 1;
}

static int persist(void *context, const struct vos_storage_typed_medium *medium)
{
    struct vos_storage_typed_pio *pio = context;
    const struct vos_storage_typed_device_profile *profile = pio->profile;
    const uint32_t index = pio->store_index;
    struct vos_storage_typed_device_layout layouts[VOS_STORAGE_TYPED_DEVICE_STORES];
    if (!vos_storage_typed_plan_device(
            profile, pio->device->block_bytes, pio->device->block_count, layouts) ||
        !vos_storage_typed_encode_device_store(
            profile, index, medium, pio->extent_backing, pio->extent_length,
            pio->encoding, pio->volume_bytes)) {
        return 0;
    }

    const struct vos_storage_typed_device_layout *layout = &layouts[index];
    const uint64_t first = profile->stores[index].first_block;
    if (!write_span(pio, first, layout->nonce) ||
        !write_span(pio, first, layout->extents)) {
        return 0;
    }
    /* Active redo must reach the medium before the checkpoint. Recovered redo
     * remains available until its arena bytes and the reusable marker persist. */
    if (!medium->journal_reusable &&
        (!write_span(pio, first, layout->redo) ||
         !write_span(pio, first, layout->journal_state))) {
        return 0;
    }
    if (!write_span(pio, first, layout->checkpoint) ||
        !write_span(pio, first, layout->arena)) {
        return 0;
    }
    if (medium->journal_reusable &&
        (!write_span(pio, first, layout->journal_state) ||
         !write_span(pio, first, layout->redo))) {
        return 0;
    }
    return write_span(pio, first, layout->fallback) &&
           vos_storage_pio_flush(pio->device) == VOS_STORAGE_PIO_OK;
}

int vos_storage_typed_open_pio(
    struct vos_storage_typed_pio *pio, struct vos_storage_typed_medium *medium,
    struct vos_storage_typed_store *store, struct vos_crypto_core *crypto,
    uint32_t crypto_slot)
{
    if (store == NULL) {
        return 0;
    }
    store->open = 0u;
    struct vos_storage_typed_device_layout layouts[VOS_STORAGE_TYPED_DEVICE_STORES];
    if (pio == NULL || pio->device == NULL || pio->store_index >= VOS_STORAGE_TYPED_DEVICE_STORES ||
        pio->snapshot == NULL || pio->encoding == NULL || pio->extent_backing == NULL ||
        medium == NULL || crypto == NULL ||
        !vos_storage_typed_plan_device(
            pio->profile, pio->device->block_bytes, pio->device->block_count, layouts)) {
        return 0;
    }
    const struct vos_storage_typed_device_profile *profile = pio->profile;
    const uint32_t index = pio->store_index;
    const struct vos_storage_typed_device_store_profile *part = &profile->stores[index];
    const size_t block_bytes = profile->block_bytes;
    if (pio->volume_bytes != part->block_count * block_bytes ||
        pio->extent_length != part->extent_bytes) {
        return 0;
    }

    for (size_t block = 0u; block < (size_t)part->block_count; ++block) {
        if (vos_storage_pio_read(pio->device, part->first_block + block,
                                 pio->snapshot + block * block_bytes, block_bytes) !=
            VOS_STORAGE_PIO_OK) {
            return 0;
        }
    }
    if (!vos_storage_typed_reopen_device_store(
            profile, index, pio->snapshot, pio->volume_bytes, medium, store, crypto, crypto_slot)) {
        return 0;
    }
    const size_t extent_offset = layouts[index].extents.first_block * block_bytes;
    copy_bytes(pio->extent_backing, pio->snapshot + extent_offset, pio->extent_length);
    return vos_storage_typed_attach_persistence(store, persist, pio);
}

// SPDX-License-Identifier: Apache-2.0
#include "vos_storage_wire.h"

#define TYPED_DEVICE_CHECKPOINT_MAGIC UINT64_C(0x314b484354534f56) /* VOSTCHK1 */
#define TYPED_DEVICE_JOURNAL_MAGIC UINT64_C(0x3154534a54534f56) /* VOSTJST1 */
#define TYPED_DEVICE_FRAME_MAGIC UINT64_C(0x3152464a54534f56) /* VOSTJFR1 */

enum {
    TYPED_DEVICE_NONCE_BYTES = 4u * 8u + VOS_CRYPTO_DIGEST_BYTES,
    TYPED_DEVICE_JOURNAL_STATE_BYTES = 16u,
    TYPED_DEVICE_FRAME_METADATA_BYTES = STORAGE_FRAME_HEADER_BYTES + VOS_CRYPTO_DIGEST_BYTES
};

static void typed_device_span(struct vos_storage_typed_device_span *span,
                              size_t *next, size_t block_bytes, size_t bytes)
{
    const size_t blocks = (bytes + block_bytes - 1u) / block_bytes;
    span->first_block = *next;
    span->block_count = blocks;
    *next += blocks;
}

int vos_storage_typed_plan_device(
    const struct vos_storage_typed_device_profile *profile,
    size_t attested_block_bytes, uint64_t attested_block_count,
    struct vos_storage_typed_device_layout layouts[VOS_STORAGE_TYPED_DEVICE_STORES])
{
    if (profile == NULL || layouts == NULL ||
        attested_block_bytes != profile->block_bytes ||
        attested_block_count != profile->block_count ||
        attested_block_bytes < TYPED_DEVICE_NONCE_BYTES ||
        attested_block_bytes > VOS_STORAGE_BLKDEV_BLOCK_BYTES ||
        attested_block_bytes % 8u != 0u ||
        attested_block_count > VOS_STORAGE_BLKDEV_MEDIUM_BYTES / attested_block_bytes) {
        return 0;
    }
    const struct vos_storage_typed_device_store_profile *first = &profile->stores[0];
    const struct vos_storage_typed_device_store_profile *second = &profile->stores[1];
    if (first->domain_id == second->domain_id) {
        return 0;
    }
    struct vos_storage_typed_device_layout candidate[VOS_STORAGE_TYPED_DEVICE_STORES];
    for (uint32_t i = 0u; i < VOS_STORAGE_TYPED_DEVICE_STORES; ++i) {
        const struct vos_storage_typed_device_store_profile *part = &profile->stores[i];
        if (part->first_block > attested_block_count ||
            part->block_count > attested_block_count - part->first_block ||
            !vos_storage_wire_valid_typed_geometry_and_limits(&part->geometry, &part->limits) ||
            part->limits.height != 0u ||
            part->redo_frames == 0u || part->redo_frames > VOS_STORAGE_TYPED_MAX_JOURNAL_FRAMES ||
            part->fresh_keys > VOS_STORAGE_TYPED_MAX_FRESH_KEYS ||
            part->retained_roots > VOS_STORAGE_MAX_SNAPSHOTS ||
            part->dead_entries > VOS_STORAGE_MAX_DEADLIST ||
            part->extent_bytes == 0u || part->extent_bytes > VOS_STORAGE_BLKDEV_MEDIUM_BYTES) {
            return 0;
        }
        const size_t interval_bytes = (size_t)part->block_count * attested_block_bytes;
        const size_t frame_bytes = TYPED_DEVICE_FRAME_METADATA_BYTES + part->geometry.block_bytes;
        if (part->geometry.arena_nodes > interval_bytes / part->geometry.block_bytes ||
            part->redo_frames > interval_bytes / frame_bytes) {
            return 0;
        }
        /* The admitted field capacities bound the checkpoint size. */
        const size_t checkpoint_bytes = CHECKPOINT_HEADER_BYTES + VOS_CRYPTO_DIGEST_BYTES +
            (size_t)part->fresh_keys * VOS_STORAGE_TYPED_KEY_BYTES +
            (size_t)part->retained_roots * 8u + (size_t)part->dead_entries * 16u +
            (size_t)part->geometry.arena_nodes * CHECKPOINT_AUTH_BYTES;
        const size_t arena_bytes = (size_t)part->geometry.arena_nodes * part->geometry.block_bytes;
        const size_t redo_bytes = (size_t)part->redo_frames * frame_bytes;
        struct vos_storage_typed_device_layout *layout = &candidate[i];
        size_t next = 0u;
        typed_device_span(&layout->nonce, &next, attested_block_bytes, TYPED_DEVICE_NONCE_BYTES);
        typed_device_span(&layout->journal_state, &next, attested_block_bytes,
                          TYPED_DEVICE_JOURNAL_STATE_BYTES);
        typed_device_span(&layout->checkpoint, &next, attested_block_bytes, checkpoint_bytes);
        typed_device_span(&layout->fallback, &next, attested_block_bytes, checkpoint_bytes);
        typed_device_span(&layout->arena, &next, attested_block_bytes, arena_bytes);
        typed_device_span(&layout->redo, &next, attested_block_bytes, redo_bytes);
        typed_device_span(&layout->extents, &next, attested_block_bytes, part->extent_bytes);
        if (next > part->block_count) {
            return 0;
        }
    }
    if (first->first_block < second->first_block + second->block_count &&
        second->first_block < first->first_block + first->block_count) {
        return 0;
    }
    layouts[0] = candidate[0];
    layouts[1] = candidate[1];
    return 1;
}

static int typed_device_select(
    const struct vos_storage_typed_device_profile *profile, uint32_t index,
    size_t length, struct vos_storage_typed_device_layout *layout)
{
    struct vos_storage_typed_device_layout layouts[VOS_STORAGE_TYPED_DEVICE_STORES];
    if (profile == NULL || index >= VOS_STORAGE_TYPED_DEVICE_STORES ||
        !vos_storage_typed_plan_device(profile, profile->block_bytes, profile->block_count, layouts) ||
        length != (size_t)profile->stores[index].block_count * profile->block_bytes) {
        return 0;
    }
    *layout = layouts[index];
    return 1;
}

static int typed_device_checkpoint_shape(
    const struct vos_storage_typed_device_store_profile *part,
    const struct vos_storage_typed_checkpoint *checkpoint)
{
    return checkpoint->committed == 1u && checkpoint->domain_id == part->domain_id &&
           checkpoint->generation != 0u &&
           (checkpoint->commit_mode == VOS_STORAGE_COMMIT_ROLLBACKABLE ||
            checkpoint->commit_mode == VOS_STORAGE_COMMIT_FRESH) &&
           checkpoint->used > 0u && checkpoint->used <= part->geometry.arena_nodes &&
           checkpoint->root < checkpoint->used &&
           checkpoint->height <= part->limits.depth_limit &&
           checkpoint->frame_count <= part->redo_frames &&
           checkpoint->fresh_key_count <= part->fresh_keys &&
           checkpoint->snapshot_count <= part->retained_roots &&
           checkpoint->dead_count <= part->dead_entries;
}

static int typed_device_decode_checkpoint(
    const struct vos_storage_typed_device_store_profile *part,
    const uint8_t *bytes, size_t length, struct vos_storage_typed_checkpoint *cp)
{
    if (get_le64(bytes) != TYPED_DEVICE_CHECKPOINT_MAGIC ||
        !all_zero(bytes + 80u, 8u + VOS_CRYPTO_DIGEST_BYTES)) {
        return 0;
    }
    cp->committed = get_le32(bytes + 8u);
    cp->commit_mode = get_le32(bytes + 12u);
    cp->domain_id = get_le64(bytes + 16u);
    cp->key_epoch = get_le64(bytes + 24u);
    cp->generation = get_le64(bytes + 32u);
    cp->root = get_le64(bytes + 40u);
    cp->height = get_le32(bytes + 48u);
    cp->frame_count = get_le32(bytes + 52u);
    cp->used = get_le64(bytes + 56u);
    cp->fresh_region_id = get_le64(bytes + 64u);
    cp->fresh_region_version = get_le64(bytes + 72u);
    copy_bytes(cp->root_digest, bytes + 120u, VOS_CRYPTO_DIGEST_BYTES);
    copy_bytes(cp->fresh_state_digest, bytes + 152u, VOS_CRYPTO_DIGEST_BYTES);
    copy_bytes(cp->payload_manifest_digest, bytes + 184u, VOS_CRYPTO_DIGEST_BYTES);
    cp->snapshot_count = get_le32(bytes + 216u);
    cp->dead_count = get_le32(bytes + 220u);
    cp->fresh_key_count = get_le32(bytes + 224u);
    if (!typed_device_checkpoint_shape(part, cp)) {
        return 0;
    }
    size_t at = CHECKPOINT_HEADER_BYTES;
    for (uint32_t i = 0u; i < cp->fresh_key_count; ++i) {
        if (!vos_storage_typed_key_decode(bytes + at, VOS_STORAGE_TYPED_KEY_BYTES,
                                          &cp->fresh_keys[i])) {
            return 0;
        }
        at += VOS_STORAGE_TYPED_KEY_BYTES;
    }
    for (uint32_t i = 0u; i < cp->snapshot_count; ++i) {
        cp->snapshots[i] = get_le64(bytes + at);
        at += 8u;
    }
    for (uint32_t i = 0u; i < cp->dead_count; ++i) {
        cp->deadlist[i].node_id = get_le64(bytes + at);
        cp->deadlist[i].birth_generation = get_le64(bytes + at + 8u);
        at += 16u;
    }
    for (size_t i = 0u; i < (size_t)cp->used; ++i) {
        cp->auth[i].valid = get_le32(bytes + at);
        cp->auth[i].kind = get_le32(bytes + at + 4u);
        cp->auth[i].generation = get_le64(bytes + at + 8u);
        copy_bytes(cp->auth[i].tag, bytes + at + 16u, VOS_CRYPTO_TAG_BYTES);
        at += CHECKPOINT_AUTH_BYTES;
    }
    copy_bytes(cp->checkpoint_mac, bytes + at, VOS_CRYPTO_DIGEST_BYTES);
    at += VOS_CRYPTO_DIGEST_BYTES;
    return vos_storage_wire_valid_typed_fresh_keys(cp) && all_zero(bytes + at, length - at);
}

static void typed_device_encode_checkpoint(
    const struct vos_storage_typed_checkpoint *cp, uint8_t *bytes)
{
    struct vos_storage_typed_ops ops;
    vos_storage_typed_init_default_ops(&ops);
    const size_t size = vos_storage_wire_serialize_typed_checkpoint(&ops, cp, bytes);
    copy_bytes(bytes + size, cp->checkpoint_mac, VOS_CRYPTO_DIGEST_BYTES);
}

int vos_storage_typed_encode_device_store(
    const struct vos_storage_typed_device_profile *profile, uint32_t store_index,
    const struct vos_storage_typed_medium *medium, const uint8_t *extent_backing,
    size_t extent_length, uint8_t *bytes, size_t length)
{
    struct vos_storage_typed_device_layout layout;
    if (bytes == NULL || medium == NULL || extent_backing == NULL ||
        !typed_device_select(profile, store_index, length, &layout)) {
        return 0;
    }
    const struct vos_storage_typed_device_store_profile *part = &profile->stores[store_index];
    if (medium->geometry.block_bytes != part->geometry.block_bytes ||
        medium->geometry.arena_nodes != part->geometry.arena_nodes ||
        medium->geometry.fan != part->geometry.fan ||
        medium->limits.height != part->limits.height ||
        medium->limits.depth_limit != part->limits.depth_limit ||
        medium->limits.visit_limit != part->limits.visit_limit ||
        medium->nonce_record.domain_id != part->domain_id ||
        medium->nonce_record.reserved_generation == 0u ||
        medium->nonce_record.reserved_generation > medium->nonce_record.max_generation ||
        extent_length != part->extent_bytes ||
        medium->journal_reusable > 1u || medium->journal_count > part->redo_frames ||
        (medium->journal_count == 0u && medium->journal_reusable == 0u) ||
        medium->has_fallback > 1u ||
        !typed_device_checkpoint_shape(part, &medium->checkpoint) ||
        !vos_storage_wire_valid_typed_fresh_keys(&medium->checkpoint) ||
        (medium->has_fallback != 0u &&
         (!typed_device_checkpoint_shape(part, &medium->fallback_checkpoint) ||
          !vos_storage_wire_valid_typed_fresh_keys(&medium->fallback_checkpoint)))) {
        return 0;
    }
    for (uint32_t i = 0u; i < medium->journal_count; ++i) {
        const struct vos_storage_typed_journal_frame *frame = &medium->journal[i];
        if (frame->occupied != 1u || frame->frame_index != i ||
            frame->target_node_id >= part->geometry.arena_nodes ||
            frame->tx_generation == 0u ||
            frame->tx_generation > medium->nonce_record.reserved_generation ||
            (frame->kind != VOS_NODE_LEAF && frame->kind != VOS_NODE_BRANCH)) {
            return 0;
        }
    }
    const size_t block_bytes = profile->block_bytes;
    const size_t node_bytes = part->geometry.block_bytes;
    zero_bytes(bytes, length);
    uint8_t *nonce = bytes + layout.nonce.first_block * block_bytes;
    put_le64(nonce, medium->nonce_record.domain_id);
    put_le64(nonce + 8u, medium->nonce_record.key_epoch);
    put_le64(nonce + 16u, medium->nonce_record.reserved_generation);
    put_le64(nonce + 24u, medium->nonce_record.max_generation);
    copy_bytes(nonce + 32u, medium->nonce_record.mac, VOS_CRYPTO_DIGEST_BYTES);
    uint8_t *journal = bytes + layout.journal_state.first_block * block_bytes;
    put_le64(journal, TYPED_DEVICE_JOURNAL_MAGIC);
    put_le32(journal + 8u, medium->journal_count);
    put_le32(journal + 12u, medium->journal_reusable);
    typed_device_encode_checkpoint(&medium->checkpoint,
                                   bytes + layout.checkpoint.first_block * block_bytes);
    if (medium->has_fallback != 0u) {
        typed_device_encode_checkpoint(&medium->fallback_checkpoint,
                                       bytes + layout.fallback.first_block * block_bytes);
    }
    copy_bytes(bytes + layout.arena.first_block * block_bytes, medium->arena_ciphertext,
               (size_t)part->geometry.arena_nodes * node_bytes);
    uint8_t *frame = bytes + layout.redo.first_block * block_bytes;
    for (uint32_t i = 0u; i < medium->journal_count; ++i) {
        const size_t payload = vos_storage_wire_serialize_typed_frame(
            part->domain_id, medium->nonce_record.key_epoch, node_bytes, &medium->journal[i], frame);
        copy_bytes(frame + payload, medium->journal[i].frame_mac, VOS_CRYPTO_DIGEST_BYTES);
        frame += payload + VOS_CRYPTO_DIGEST_BYTES;
    }
    copy_bytes(bytes + layout.extents.first_block * block_bytes, extent_backing, extent_length);
    return 1;
}

int vos_storage_typed_reopen_device_store(
    const struct vos_storage_typed_device_profile *profile, uint32_t store_index,
    const uint8_t *bytes, size_t length,
    struct vos_storage_typed_medium *medium, struct vos_storage_typed_store *store,
    struct vos_crypto_core *crypto, uint32_t crypto_slot)
{
    if (store == NULL) {
        return 0;
    }
    zero_bytes((uint8_t *)store, sizeof(*store));
    struct vos_storage_typed_device_layout layout;
    if (bytes == NULL || medium == NULL ||
        !typed_device_select(profile, store_index, length, &layout)) {
        return 0;
    }
    const struct vos_storage_typed_device_store_profile *part = &profile->stores[store_index];
    const size_t block_bytes = profile->block_bytes;
    const size_t node_bytes = part->geometry.block_bytes;
    const uint8_t *nonce = bytes + layout.nonce.first_block * block_bytes;
    const uint8_t *journal = bytes + layout.journal_state.first_block * block_bytes;
    const uint32_t count = get_le32(journal + 8u);
    const uint32_t reusable = get_le32(journal + 12u);
    if (!all_zero(nonce + TYPED_DEVICE_NONCE_BYTES, block_bytes - TYPED_DEVICE_NONCE_BYTES) ||
        get_le64(journal) != TYPED_DEVICE_JOURNAL_MAGIC ||
        !all_zero(journal + TYPED_DEVICE_JOURNAL_STATE_BYTES,
                  block_bytes - TYPED_DEVICE_JOURNAL_STATE_BYTES) ||
        count > part->redo_frames || reusable > 1u || (count == 0u && reusable == 0u)) {
        return 0;
    }
    zero_bytes((uint8_t *)medium, sizeof(*medium));
    medium->geometry = part->geometry;
    medium->limits = part->limits;
    medium->nonce_record.domain_id = get_le64(nonce);
    medium->nonce_record.key_epoch = get_le64(nonce + 8u);
    medium->nonce_record.reserved_generation = get_le64(nonce + 16u);
    medium->nonce_record.max_generation = get_le64(nonce + 24u);
    copy_bytes(medium->nonce_record.mac, nonce + 32u, VOS_CRYPTO_DIGEST_BYTES);
    medium->journal_count = count;
    medium->journal_reusable = reusable;
    if (!typed_device_decode_checkpoint(part, bytes + layout.checkpoint.first_block * block_bytes,
                                        layout.checkpoint.block_count * block_bytes,
                                        &medium->checkpoint)) {
        zero_bytes((uint8_t *)&medium->checkpoint, sizeof(medium->checkpoint));
    }
    medium->has_fallback = (uint32_t)typed_device_decode_checkpoint(
        part, bytes + layout.fallback.first_block * block_bytes, layout.fallback.block_count * block_bytes,
        &medium->fallback_checkpoint);
    if (!medium->has_fallback) {
        zero_bytes((uint8_t *)&medium->fallback_checkpoint, sizeof(medium->fallback_checkpoint));
    }
    copy_bytes(medium->arena_ciphertext, bytes + layout.arena.first_block * block_bytes,
               (size_t)part->geometry.arena_nodes * node_bytes);
    const uint8_t *frame = bytes + layout.redo.first_block * block_bytes;
    for (uint32_t i = 0u; i < count; ++i) {
        struct vos_storage_typed_journal_frame *decoded = &medium->journal[i];
        decoded->occupied = (uint32_t)(
            get_le64(frame) == TYPED_DEVICE_FRAME_MAGIC &&
            get_le64(frame + 8u) == part->domain_id &&
            get_le64(frame + 16u) == medium->nonce_record.key_epoch);
        decoded->tx_generation = get_le64(frame + 24u);
        decoded->frame_index = get_le32(frame + 32u);
        decoded->kind = get_le32(frame + 36u);
        decoded->target_node_id = get_le64(frame + 40u);
        copy_bytes(decoded->tag, frame + 48u, VOS_CRYPTO_TAG_BYTES);
        copy_bytes(decoded->content_digest, frame + 64u, VOS_CRYPTO_DIGEST_BYTES);
        copy_bytes(decoded->ciphertext, frame + STORAGE_FRAME_HEADER_BYTES, node_bytes);
        copy_bytes(decoded->frame_mac, frame + STORAGE_FRAME_HEADER_BYTES + node_bytes,
                   VOS_CRYPTO_DIGEST_BYTES);
        frame += TYPED_DEVICE_FRAME_METADATA_BYTES + node_bytes;
    }
    return vos_storage_typed_reopen(medium, store, crypto, crypto_slot, part->domain_id);
}

int vos_storage_typed_read_device_extent(
    const struct vos_storage_typed_device_profile *profile, uint32_t store_index,
    const struct vos_storage_typed_store *store, const struct vos_storage_typed_key *key,
    const uint8_t *bytes, size_t length,
    uint8_t *plaintext_out, size_t plaintext_capacity, size_t *length_out)
{
    struct vos_storage_typed_device_layout layout;
    if (bytes == NULL || key == NULL || length_out == NULL ||
        !typed_device_select(profile, store_index, length, &layout)) {
        return 0;
    }
    const struct vos_storage_typed_device_store_profile *part = &profile->stores[store_index];
    struct vos_storage_extent extent;
    const uint64_t base = part->first_block + layout.extents.first_block;
    if (vos_storage_typed_lookup(store, part->domain_id, key, &extent) != VOS_TREE_FOUND ||
        extent.block_address < base || extent.block_address - base >= layout.extents.block_count) {
        return 0;
    }
    const size_t offset = (size_t)(extent.block_address - base) * profile->block_bytes;
    if (offset >= part->extent_bytes || extent.byte_length > part->extent_bytes - offset) {
        return 0;
    }
    return vos_storage_wire_open_typed_extent(
        store, &extent, bytes + layout.extents.first_block * profile->block_bytes + offset,
        (size_t)extent.byte_length, plaintext_out, plaintext_capacity, length_out);
}

// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_STORAGE_WIRE_H
#define VOS_STORAGE_WIRE_H

#include "vos_storage_publish.h"

/* Internal wire primitives shared by publication and the typed device adapters. */
#define TYPED_STORAGE_FRAME_TAG UINT64_C(0x3152464a54534f56) /* VOSTJFR1 */
#define TYPED_STORAGE_CHECKPOINT_TAG UINT64_C(0x314b484354534f56) /* VOSTCHK1 */

enum {
    CHECKPOINT_HEADER_BYTES = 8u + 4u + 4u + 8u + 8u + 8u + 8u + 4u + 4u + 8u +
                              8u + 8u + 8u + 4u * VOS_CRYPTO_DIGEST_BYTES + 4u + 4u + 4u,
    CHECKPOINT_AUTH_BYTES = 4u + 4u + 8u + VOS_CRYPTO_TAG_BYTES,
    STORAGE_FRAME_HEADER_BYTES = 48u + VOS_CRYPTO_TAG_BYTES + VOS_CRYPTO_DIGEST_BYTES
};

static inline void zero_bytes(uint8_t *dst, size_t length)
{
    if (dst == NULL) {
        return;
    }
    for (size_t i = 0u; i < length; ++i) {
        dst[i] = 0u;
    }
}

static inline void copy_bytes(uint8_t *dst, const uint8_t *src, size_t length)
{
    for (size_t i = 0u; i < length; ++i) {
        dst[i] = src[i];
    }
}

static inline int equal_bytes_ct(const uint8_t *a, const uint8_t *b, size_t length)
{
    uint8_t diff = 0u;
    for (size_t i = 0u; i < length; ++i) {
        diff |= (uint8_t)(a[i] ^ b[i]);
    }
    return diff == 0u;
}

static inline void put_le32(uint8_t *dst, uint32_t value)
{
    for (uint32_t i = 0u; i < 4u; ++i) {
        dst[i] = (uint8_t)(value >> (8u * i));
    }
}

static inline void put_le64(uint8_t *dst, uint64_t value)
{
    for (uint32_t i = 0u; i < 8u; ++i) {
        dst[i] = (uint8_t)(value >> (8u * i));
    }
}

static inline uint64_t get_le64(const uint8_t *src)
{
    uint64_t result = 0u;
    for (uint32_t i = 0u; i < 8u; ++i) {
        result |= (uint64_t)src[i] << (8u * i);
    }
    return result;
}

static inline uint32_t get_le32(const uint8_t *src)
{
    uint32_t result = 0u;
    for (uint32_t i = 0u; i < 4u; ++i) {
        result |= (uint32_t)src[i] << (8u * i);
    }
    return result;
}

static inline int all_zero(const uint8_t *buf, size_t length)
{
    uint8_t acc = 0u;
    for (size_t i = 0u; i < length; ++i) {
        acc |= buf[i];
    }
    return acc == 0u;
}

int vos_storage_wire_valid_typed_geometry_and_limits(
    const struct vos_node_geometry *geometry, const struct vos_tree_limits *limits);
int vos_storage_wire_valid_typed_fresh_keys(
    const struct vos_storage_typed_checkpoint *checkpoint);
size_t vos_storage_wire_serialize_typed_checkpoint(
    const struct vos_storage_typed_ops *ops,
    const struct vos_storage_typed_checkpoint *checkpoint, uint8_t *bytes);
size_t vos_storage_wire_serialize_typed_frame(
    uint64_t domain_id, uint64_t key_epoch, size_t node_bytes,
    const struct vos_storage_typed_journal_frame *frame, uint8_t *bytes);

/* The extent comes from a successful lookup on this serialized open store. */
int vos_storage_wire_open_typed_extent(
    const struct vos_storage_typed_store *store, const struct vos_storage_extent *extent,
    const uint8_t *ciphertext, size_t ciphertext_length,
    uint8_t *plaintext_out, size_t plaintext_capacity, size_t *length_out);

#endif

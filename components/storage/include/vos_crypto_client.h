// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_CRYPTO_CLIENT_H
#define VOS_CRYPTO_CLIENT_H

#include <stddef.h>
#include <stdint.h>

enum {
    VOS_CRYPTO_NONCE_BYTES = 12u,
    VOS_CRYPTO_TAG_BYTES = 16u,
    VOS_CRYPTO_DIGEST_BYTES = 32u,
    VOS_CRYPTO_MAX_DOMAINS = 4u
};

enum vos_crypto_domain_kind {
    VOS_CRYPTO_DOMAIN_SYSTEM = 0u,
    VOS_CRYPTO_DOMAIN_USER = 1u,
    VOS_CRYPTO_DOMAIN_CHECKPOINT = 2u,
    VOS_CRYPTO_DOMAIN_EPOCH = 3u
};

struct vos_crypto_core;

struct vos_crypto_domain_binding {
    uint64_t domain_id;
    uint64_t key_epoch;
    uint64_t key_context;
    uint32_t has_epoch_seal;
    uint32_t epoch_available;
};

/* Refuses inactive and invalid slots without changing the caller's binding. */
int vos_crypto_core_domain_binding(const struct vos_crypto_core *core,
                                   uint32_t slot,
                                   struct vos_crypto_domain_binding *binding);

/* Return the current epoch and root only after authenticating the exact state. */
int vos_crypto_core_recover_epoch(const struct vos_crypto_core *core,
                                  uint32_t slot,
                                  uint64_t region_id, uint64_t region_version,
                                  const uint8_t state_digest[VOS_CRYPTO_DIGEST_BYTES],
                                  uint64_t *sealed_epoch_out,
                                  uint8_t epoch_root_out[VOS_CRYPTO_DIGEST_BYTES]);

int vos_crypto_core_seal(const struct vos_crypto_core *core, uint32_t slot,
                         const uint8_t nonce[VOS_CRYPTO_NONCE_BYTES],
                         const uint8_t *aad, size_t aad_length,
                         const uint8_t *plaintext, size_t length,
                         uint8_t *ciphertext,
                         uint8_t tag[VOS_CRYPTO_TAG_BYTES]);

int vos_crypto_core_open(const struct vos_crypto_core *core, uint32_t slot,
                         const uint8_t nonce[VOS_CRYPTO_NONCE_BYTES],
                         const uint8_t *aad, size_t aad_length,
                         const uint8_t *ciphertext, size_t length,
                         const uint8_t tag[VOS_CRYPTO_TAG_BYTES],
                         uint8_t *plaintext);

int vos_crypto_core_keyed_digest(const struct vos_crypto_core *core,
                                 uint32_t slot,
                                 const uint8_t *plaintext, size_t length,
                                 uint8_t digest[VOS_CRYPTO_DIGEST_BYTES]);

int vos_crypto_core_commit_mac(const struct vos_crypto_core *core,
                               uint32_t slot,
                               const uint8_t *record, size_t length,
                               uint8_t mac[VOS_CRYPTO_DIGEST_BYTES]);

int vos_crypto_core_verify_commit_mac(const struct vos_crypto_core *core,
                                      uint32_t slot,
                                      const uint8_t *record, size_t length,
                                      const uint8_t expected[VOS_CRYPTO_DIGEST_BYTES]);

int vos_crypto_core_seal_epoch(struct vos_crypto_core *core, uint32_t slot,
                               uint64_t region_id, uint64_t region_version,
                               const uint8_t state_digest[VOS_CRYPTO_DIGEST_BYTES],
                               uint64_t *sealed_epoch_out,
                               uint8_t epoch_root_out[VOS_CRYPTO_DIGEST_BYTES]);

int vos_crypto_core_verify_epoch(const struct vos_crypto_core *core,
                                 uint32_t slot, uint64_t expected_epoch,
                                 uint64_t region_id, uint64_t region_version,
                                 const uint8_t state_digest[VOS_CRYPTO_DIGEST_BYTES],
                                 const uint8_t epoch_root[VOS_CRYPTO_DIGEST_BYTES]);

#endif

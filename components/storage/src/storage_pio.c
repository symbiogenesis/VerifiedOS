// SPDX-License-Identifier: Apache-2.0
#include "vos_storage_pio.h"

#include "vos_storage_publish.h"

/* [The register layout](../../../interfaces/block-device-contract.md#register-layout)
 * fixes these indices in units of aligned 64-bit accesses. */
enum {
    PIO_VERSION = 0u,
    PIO_BLOCK_BYTES = 1u,
    PIO_BLOCK_COUNT = 2u,
    PIO_STATUS = 3u,
    PIO_RESULT = 4u,
    PIO_BLOCK = 5u,
    PIO_COMMAND = 6u,
    PIO_ACK = 7u,
    PIO_DATA = 32u,
    PIO_IDLE = 0u,
    PIO_BUSY = 1u,
    PIO_DONE = 2u,
    PIO_ERROR = 3u,
    PIO_READ = 1u,
    PIO_WRITE = 2u,
    PIO_FLUSH = 3u,
    PIO_IO = 4u,
    PIO_WORD_BYTES = 8u
};

static int load_word(const struct vos_storage_pio_device *device,
                     size_t word, uint64_t *value)
{
    const struct vos_storage_pio_mmio *const mmio = device->mmio;
#ifndef VOS_STORAGE_TARGET
    if (mmio == NULL) {
        return device->bus.load(device->bus.context, word, value);
    }
#endif
    if (word >= mmio->word_count) {
        return 0;
    }
    *value = mmio->words[word];
    return 1;
}

static int store_word(const struct vos_storage_pio_device *device,
                      size_t word, uint64_t value)
{
    const struct vos_storage_pio_mmio *const mmio = device->mmio;
#ifndef VOS_STORAGE_TARGET
    if (mmio == NULL) {
        return device->bus.store(device->bus.context, word, value);
    }
#endif
    if (word >= mmio->word_count) {
        return 0;
    }
    mmio->words[word] = value;
    return 1;
}

static int supported_block_size(size_t block_bytes)
{
    return block_bytes != 0u && block_bytes <= VOS_STORAGE_BLKDEV_BLOCK_BYTES &&
           block_bytes % PIO_WORD_BYTES == 0u;
}

static enum vos_storage_pio_result bind_candidate(
    struct vos_storage_pio_device *device,
    const struct vos_storage_pio_device *candidate)
{
    if (device == NULL || !supported_block_size(candidate->block_bytes) ||
        candidate->block_count == 0u || candidate->completion_reads == 0u) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    uint64_t version = 0u, observed_bytes = 0u, observed_count = 0u, status = 0u;
    if (!load_word(candidate, PIO_VERSION, &version) ||
        !load_word(candidate, PIO_BLOCK_BYTES, &observed_bytes) ||
        !load_word(candidate, PIO_BLOCK_COUNT, &observed_count) ||
        !load_word(candidate, PIO_STATUS, &status)) {
        return VOS_STORAGE_PIO_TRANSPORT_ERROR;
    }
    if (version != 1u || observed_bytes != candidate->block_bytes ||
        observed_count != candidate->block_count || status != PIO_IDLE) {
        return VOS_STORAGE_PIO_PROTOCOL_ERROR;
    }
#ifndef VOS_STORAGE_TARGET
    device->bus = candidate->bus;
#endif
    device->mmio = candidate->mmio;
    device->block_bytes = candidate->block_bytes;
    device->block_count = candidate->block_count;
    device->completion_reads = candidate->completion_reads;
    device->requires_reset = 0u;
    return VOS_STORAGE_PIO_OK;
}

#ifndef VOS_STORAGE_TARGET
enum vos_storage_pio_result vos_storage_pio_bind(
    struct vos_storage_pio_device *device, const struct vos_storage_pio_bus *bus,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads)
{
    if (bus == NULL || bus->load == NULL || bus->store == NULL) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    const struct vos_storage_pio_device candidate = {
        .bus = *bus,
        .block_bytes = block_bytes,
        .block_count = block_count,
        .completion_reads = completion_reads,
    };
    return bind_candidate(device, &candidate);
}
#endif

enum vos_storage_pio_result vos_storage_pio_bind_mmio(
    struct vos_storage_pio_device *device, struct vos_storage_pio_mmio *mmio,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads)
{
    if (mmio == NULL || mmio->words == NULL ||
        mmio->word_count < PIO_DATA + block_bytes / PIO_WORD_BYTES) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    const struct vos_storage_pio_device candidate = {
        .mmio = mmio,
        .block_bytes = block_bytes,
        .block_count = block_count,
        .completion_reads = completion_reads,
    };
    return bind_candidate(device, &candidate);
}

static uint64_t pack_word(const uint8_t *bytes)
{
    uint64_t word = 0u;
    for (size_t i = 0u; i < PIO_WORD_BYTES; ++i) {
        word |= (uint64_t)bytes[i] << (8u * i);
    }
    return word;
}

static void unpack_word(uint64_t word, uint8_t *bytes)
{
    for (size_t i = 0u; i < PIO_WORD_BYTES; ++i) {
        bytes[i] = (uint8_t)(word >> (8u * i));
    }
}

static enum vos_storage_pio_result wait_for_completion(
    const struct vos_storage_pio_device *device)
{
    for (uint32_t remaining = device->completion_reads; remaining > 0u; --remaining) {
        uint64_t status = 0u;
        if (!load_word(device, PIO_STATUS, &status)) {
            return VOS_STORAGE_PIO_TRANSPORT_ERROR;
        }
        if (status == PIO_DONE) {
            return VOS_STORAGE_PIO_OK;
        }
        if (status == PIO_ERROR) {
            uint64_t result = 0u;
            if (!load_word(device, PIO_RESULT, &result)) {
                return VOS_STORAGE_PIO_TRANSPORT_ERROR;
            }
            return result == PIO_IO ? VOS_STORAGE_PIO_IO_ERROR : VOS_STORAGE_PIO_PROTOCOL_ERROR;
        }
        if (status != PIO_BUSY) {
            return VOS_STORAGE_PIO_PROTOCOL_ERROR;
        }
    }
    return VOS_STORAGE_PIO_TIMEOUT;
}

static enum vos_storage_pio_result issue_command(
    const struct vos_storage_pio_device *device, uint64_t command, uint64_t block,
    const uint8_t *input)
{
    uint64_t status = 0u;
    if (!load_word(device, PIO_STATUS, &status)) {
        return VOS_STORAGE_PIO_TRANSPORT_ERROR;
    }
    if (status != PIO_IDLE) {
        return VOS_STORAGE_PIO_PROTOCOL_ERROR;
    }
    if (command != PIO_FLUSH && !store_word(device, PIO_BLOCK, block)) {
        return VOS_STORAGE_PIO_TRANSPORT_ERROR;
    }
    if (command == PIO_WRITE) {
        for (size_t at = 0u; at < device->block_bytes; at += PIO_WORD_BYTES) {
            if (!store_word(device, PIO_DATA + at / PIO_WORD_BYTES, pack_word(input + at))) {
                return VOS_STORAGE_PIO_TRANSPORT_ERROR;
            }
        }
    }
    if (!store_word(device, PIO_COMMAND, command)) {
        return VOS_STORAGE_PIO_TRANSPORT_ERROR;
    }
    return wait_for_completion(device);
}

static enum vos_storage_pio_result finish_command(
    const struct vos_storage_pio_device *device, enum vos_storage_pio_result result,
    uint8_t *output)
{
    uint8_t snapshot[VOS_STORAGE_BLKDEV_BLOCK_BYTES];
    if (result == VOS_STORAGE_PIO_OK && output != NULL) {
        for (size_t at = 0u; at < device->block_bytes; at += PIO_WORD_BYTES) {
            uint64_t word = 0u;
            if (!load_word(device, PIO_DATA + at / PIO_WORD_BYTES, &word)) {
                return VOS_STORAGE_PIO_TRANSPORT_ERROR;
            }
            unpack_word(word, snapshot + at);
        }
    }
    if (!store_word(device, PIO_ACK, 1u)) {
        return VOS_STORAGE_PIO_TRANSPORT_ERROR;
    }
    if (result == VOS_STORAGE_PIO_OK && output != NULL) {
        for (size_t i = 0u; i < device->block_bytes; ++i) {
            output[i] = snapshot[i];
        }
    }
    return result;
}

static enum vos_storage_pio_result run_command(
    struct vos_storage_pio_device *device, uint64_t command, uint64_t block,
    const uint8_t *input, uint8_t *output, size_t length)
{
    if (device == NULL ||
#ifndef VOS_STORAGE_TARGET
        (device->mmio == NULL && device->bus.load == NULL) ||
#else
        device->mmio == NULL ||
#endif
        (command != PIO_FLUSH && (block >= device->block_count || length != device->block_bytes ||
                                  (input == NULL && output == NULL)))) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    if (device->requires_reset != 0u) {
        return VOS_STORAGE_PIO_RESET_REQUIRED;
    }
    enum vos_storage_pio_result result = issue_command(device, command, block, input);
    if (result == VOS_STORAGE_PIO_OK || result == VOS_STORAGE_PIO_IO_ERROR) {
        result = finish_command(device, result, output);
    }
    if (result != VOS_STORAGE_PIO_OK && result != VOS_STORAGE_PIO_IO_ERROR) {
        device->requires_reset = 1u;
    }
    return result;
}

enum vos_storage_pio_result vos_storage_pio_read(
    struct vos_storage_pio_device *device, uint64_t block, uint8_t *bytes, size_t length)
{
    return run_command(device, PIO_READ, block, NULL, bytes, length);
}

enum vos_storage_pio_result vos_storage_pio_write(
    struct vos_storage_pio_device *device, uint64_t block, const uint8_t *bytes, size_t length)
{
    return run_command(device, PIO_WRITE, block, bytes, NULL, length);
}

enum vos_storage_pio_result vos_storage_pio_flush(struct vos_storage_pio_device *device)
{
    return run_command(device, PIO_FLUSH, 0u, NULL, NULL, 0u);
}

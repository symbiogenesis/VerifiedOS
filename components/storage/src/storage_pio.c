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

enum pio_effect {
    PIO_COMPLETE,
    PIO_LOAD_WORD,
    PIO_STORE_WORD
};

enum pio_step {
    BIND_VERSION,
    BIND_BLOCK_BYTES,
    BIND_BLOCK_COUNT,
    BIND_STATUS,
    COMMAND_STATUS,
    COMMAND_BLOCK,
    COMMAND_STAGE,
    COMMAND_ISSUE,
    COMMAND_POLL,
    COMMAND_RESULT,
    COMMAND_DATA,
    COMMAND_ACK
};

struct pio_transfer {
    volatile uint64_t *aperture;
    size_t word;
    uint64_t value;
    enum vos_storage_pio_result result;

    struct vos_storage_pio_device *device;
    const struct vos_storage_pio_mmio *mmio;
#ifndef VOS_STORAGE_TARGET
    const struct vos_storage_pio_bus *bus;
#endif
    const uint8_t *input;
    uint8_t *output;
    size_t block_bytes;
    uint64_t block_count;
    uint64_t block;
    uint64_t command;
    size_t offset;
    uint32_t completion_reads;
    enum pio_step step;
    int geometry_matches;
    uint8_t snapshot[VOS_STORAGE_BLKDEV_BLOCK_BYTES];
};

#ifdef VOS_STORAGE_TARGET
/* [The scalar target driver](storage_pio_target.s) reads these fields. */
_Static_assert(offsetof(struct pio_transfer, aperture) == 0u, "PIO aperture offset");
_Static_assert(offsetof(struct pio_transfer, word) == 8u, "PIO word offset");
_Static_assert(offsetof(struct pio_transfer, value) == 16u, "PIO value offset");
_Static_assert(offsetof(struct pio_transfer, result) == 24u, "PIO result offset");
_Static_assert(sizeof(struct pio_transfer) <= 256u, "PIO private frame capacity");
_Static_assert(PIO_COMPLETE == 0 && PIO_LOAD_WORD == 1 && PIO_STORE_WORD == 2,
               "PIO effect encoding");
_Static_assert(PIO_READ == 1 && PIO_WRITE == 2 && PIO_FLUSH == 3, "PIO command encoding");
#define PIO_STAGE
#else
#define PIO_STAGE static
#endif

static enum pio_effect complete(struct pio_transfer *transfer,
                                enum vos_storage_pio_result result)
{
    transfer->result = result;
    return PIO_COMPLETE;
}

static enum pio_effect abort_effect(struct pio_transfer *transfer,
                                    enum vos_storage_pio_result result)
{
    if (transfer->step >= COMMAND_STATUS) {
        transfer->device->requires_reset = 1u;
    }
    return complete(transfer, result);
}

static enum pio_effect request(struct pio_transfer *transfer, enum pio_step step,
                               size_t word, enum pio_effect effect)
{
    transfer->step = step;
    transfer->word = word;
    if (transfer->mmio != NULL && word >= transfer->mmio->word_count) {
        return abort_effect(transfer, VOS_STORAGE_PIO_TRANSPORT_ERROR);
    }
    return effect;
}

static enum pio_effect read_word(struct pio_transfer *transfer, enum pio_step step, size_t word)
{
    return request(transfer, step, word, PIO_LOAD_WORD);
}

static enum pio_effect write_word(struct pio_transfer *transfer, enum pio_step step,
                                  size_t word, uint64_t value)
{
    transfer->value = value;
    return request(transfer, step, word, PIO_STORE_WORD);
}

static int supported_block_size(size_t block_bytes)
{
    return block_bytes != 0u && block_bytes <= VOS_STORAGE_BLKDEV_BLOCK_BYTES &&
           block_bytes % PIO_WORD_BYTES == 0u;
}

PIO_STAGE enum pio_effect vos_storage_pio_begin_bind(
    struct pio_transfer *transfer, struct vos_storage_pio_device *device,
    struct vos_storage_pio_mmio *mmio, size_t block_bytes, uint64_t block_count,
    uint32_t completion_reads)
{
    if (device == NULL || !supported_block_size(block_bytes) ||
        block_count == 0u || completion_reads == 0u) {
        return complete(transfer, VOS_STORAGE_PIO_REFUSED);
    }
    if (mmio != NULL) {
        if (mmio->words == NULL || mmio->word_count < PIO_DATA + block_bytes / PIO_WORD_BYTES) {
            return complete(transfer, VOS_STORAGE_PIO_REFUSED);
        }
        transfer->aperture = mmio->words;
    } else {
#ifdef VOS_STORAGE_TARGET
        return complete(transfer, VOS_STORAGE_PIO_REFUSED);
#else
        transfer->aperture = NULL;
#endif
    }
    transfer->device = device;
    transfer->mmio = mmio;
    transfer->block_bytes = block_bytes;
    transfer->block_count = block_count;
    transfer->completion_reads = completion_reads;
    transfer->geometry_matches = 1;
    return read_word(transfer, BIND_VERSION, PIO_VERSION);
}

static enum pio_effect finish_bind(struct pio_transfer *transfer, uint64_t status)
{
    if (!transfer->geometry_matches || status != PIO_IDLE) {
        return complete(transfer, VOS_STORAGE_PIO_PROTOCOL_ERROR);
    }
    struct vos_storage_pio_device *const device = transfer->device;
#ifndef VOS_STORAGE_TARGET
    if (transfer->bus != NULL) {
        device->bus = *transfer->bus;
    } else {
        const struct vos_storage_pio_bus no_bus = {0};
        device->bus = no_bus;
    }
#endif
    device->mmio = transfer->mmio;
    device->block_bytes = transfer->block_bytes;
    device->block_count = transfer->block_count;
    device->completion_reads = transfer->completion_reads;
    device->requires_reset = 0u;
    return complete(transfer, VOS_STORAGE_PIO_OK);
}

PIO_STAGE enum pio_effect vos_storage_pio_begin_command(
    struct pio_transfer *transfer, struct vos_storage_pio_device *device,
    uint64_t command, uint64_t block, const uint8_t *input, uint8_t *output, size_t length)
{
    if (device == NULL ||
#ifndef VOS_STORAGE_TARGET
        (device->mmio == NULL && device->bus.load == NULL) ||
#else
        device->mmio == NULL ||
#endif
        (command != PIO_FLUSH && (block >= device->block_count || length != device->block_bytes ||
                                  (input == NULL && output == NULL)))) {
        return complete(transfer, VOS_STORAGE_PIO_REFUSED);
    }
    if (device->requires_reset != 0u) {
        return complete(transfer, VOS_STORAGE_PIO_RESET_REQUIRED);
    }
    transfer->device = device;
    transfer->mmio = device->mmio;
#ifndef VOS_STORAGE_TARGET
    transfer->bus = &device->bus;
    if (device->mmio == NULL) {
        transfer->aperture = NULL;
    } else
#endif
    {
        transfer->aperture = device->mmio->words;
    }
    transfer->block_bytes = device->block_bytes;
    transfer->completion_reads = device->completion_reads;
    transfer->block = block;
    transfer->command = command;
    transfer->input = input;
    transfer->output = output;
    transfer->offset = 0u;
    return read_word(transfer, COMMAND_STATUS, PIO_STATUS);
}

static enum pio_effect stage_word(struct pio_transfer *transfer)
{
    const size_t offset = transfer->offset;
    uint64_t word = 0u;
    for (size_t i = 0u; i < PIO_WORD_BYTES; ++i) {
        word |= (uint64_t)transfer->input[offset + i] << (8u * i);
    }
    return write_word(transfer, COMMAND_STAGE, PIO_DATA + offset / PIO_WORD_BYTES, word);
}

static enum pio_effect after_poll(struct pio_transfer *transfer, uint64_t status)
{
    if (status == PIO_BUSY) {
        if (transfer->completion_reads == 0u) {
            return abort_effect(transfer, VOS_STORAGE_PIO_TIMEOUT);
        }
        return read_word(transfer, COMMAND_POLL, PIO_STATUS);
    }
    if (status == PIO_ERROR) {
        return read_word(transfer, COMMAND_RESULT, PIO_RESULT);
    }
    if (status != PIO_DONE) {
        return abort_effect(transfer, VOS_STORAGE_PIO_PROTOCOL_ERROR);
    }
    transfer->result = VOS_STORAGE_PIO_OK;
    if (transfer->output != NULL) {
        return read_word(transfer, COMMAND_DATA, PIO_DATA);
    }
    return write_word(transfer, COMMAND_ACK, PIO_ACK, 1u);
}

static enum pio_effect read_data(struct pio_transfer *transfer, uint64_t value)
{
    const size_t offset = transfer->offset;
    for (size_t i = 0u; i < PIO_WORD_BYTES; ++i) {
        transfer->snapshot[offset + i] = (uint8_t)(value >> (8u * i));
    }
    transfer->offset += PIO_WORD_BYTES;
    if (transfer->offset < transfer->block_bytes) {
        return read_word(transfer, COMMAND_DATA, PIO_DATA + transfer->offset / PIO_WORD_BYTES);
    }
    return write_word(transfer, COMMAND_ACK, PIO_ACK, 1u);
}

PIO_STAGE enum pio_effect vos_storage_pio_commit_effect(
    struct pio_transfer *transfer, int succeeded, uint64_t value)
{
    if (!succeeded) {
        return abort_effect(transfer, VOS_STORAGE_PIO_TRANSPORT_ERROR);
    }
    const enum pio_step step = transfer->step;
    if (step == BIND_VERSION) {
        transfer->geometry_matches = value == 1u;
        return read_word(transfer, BIND_BLOCK_BYTES, PIO_BLOCK_BYTES);
    }
    if (step == BIND_BLOCK_BYTES) {
        transfer->geometry_matches &= value == transfer->block_bytes;
        return read_word(transfer, BIND_BLOCK_COUNT, PIO_BLOCK_COUNT);
    }
    if (step == BIND_BLOCK_COUNT) {
        transfer->geometry_matches &= value == transfer->block_count;
        return read_word(transfer, BIND_STATUS, PIO_STATUS);
    }
    if (step == BIND_STATUS) {
        return finish_bind(transfer, value);
    }
    if (step == COMMAND_STATUS) {
        if (value != PIO_IDLE) {
            return abort_effect(transfer, VOS_STORAGE_PIO_PROTOCOL_ERROR);
        }
        if (transfer->command != PIO_FLUSH) {
            return write_word(transfer, COMMAND_BLOCK, PIO_BLOCK, transfer->block);
        }
        return write_word(transfer, COMMAND_ISSUE, PIO_COMMAND, transfer->command);
    }
    if (step == COMMAND_STAGE) {
        transfer->offset += PIO_WORD_BYTES;
        if (transfer->offset < transfer->block_bytes) {
            return stage_word(transfer);
        }
        return write_word(transfer, COMMAND_ISSUE, PIO_COMMAND, transfer->command);
    }
    if (step == COMMAND_BLOCK) {
        if (transfer->command == PIO_WRITE) {
            return stage_word(transfer);
        }
        return write_word(transfer, COMMAND_ISSUE, PIO_COMMAND, transfer->command);
    }
    if (step == COMMAND_ISSUE) {
        if (transfer->completion_reads == 0u) {
            return abort_effect(transfer, VOS_STORAGE_PIO_TIMEOUT);
        }
        return read_word(transfer, COMMAND_POLL, PIO_STATUS);
    }
    if (step == COMMAND_POLL) {
        --transfer->completion_reads;
        return after_poll(transfer, value);
    }
    if (step == COMMAND_DATA) {
        return read_data(transfer, value);
    }
    if (step == COMMAND_RESULT) {
        if (value != PIO_IO) {
            return abort_effect(transfer, VOS_STORAGE_PIO_PROTOCOL_ERROR);
        }
        transfer->result = VOS_STORAGE_PIO_IO_ERROR;
        return write_word(transfer, COMMAND_ACK, PIO_ACK, 1u);
    }
    if (transfer->result == VOS_STORAGE_PIO_OK && transfer->output != NULL) {
        for (size_t i = 0u; i < transfer->block_bytes; ++i) {
            transfer->output[i] = transfer->snapshot[i];
        }
    }
    return PIO_COMPLETE;
}

#if !defined(VOS_STORAGE_TARGET) || defined(VOS_STORAGE_NATIVE_MMIO_CONTROL)
static enum vos_storage_pio_result run_effects(struct pio_transfer *transfer,
                                               enum pio_effect effect)
{
    while (effect != PIO_COMPLETE) {
        uint64_t value = 0u;
        int succeeded = 1;
#ifndef VOS_STORAGE_TARGET
        if (transfer->aperture == NULL) {
            const struct vos_storage_pio_bus *const bus = transfer->bus;
            if (effect == PIO_LOAD_WORD) {
                succeeded = bus->load(bus->context, transfer->word, &value);
            } else {
                succeeded = bus->store(bus->context, transfer->word, transfer->value);
            }
        } else
#endif
        if (effect == PIO_LOAD_WORD) {
            value = transfer->aperture[transfer->word];
        } else {
            transfer->aperture[transfer->word] = transfer->value;
        }
        effect = vos_storage_pio_commit_effect(transfer, succeeded, value);
    }
    return transfer->result;
}

#ifndef VOS_STORAGE_TARGET
enum vos_storage_pio_result vos_storage_pio_bind(
    struct vos_storage_pio_device *device, const struct vos_storage_pio_bus *bus,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads)
{
    if (bus == NULL || bus->load == NULL || bus->store == NULL) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    const struct vos_storage_pio_bus checked_bus = *bus;
    struct pio_transfer transfer = {.bus = &checked_bus};
    const enum pio_effect effect = vos_storage_pio_begin_bind(
        &transfer, device, NULL, block_bytes, block_count, completion_reads);
    return run_effects(&transfer, effect);
}
#endif

enum vos_storage_pio_result vos_storage_pio_bind_mmio(
    struct vos_storage_pio_device *device, struct vos_storage_pio_mmio *mmio,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads)
{
    if (mmio == NULL) {
        return VOS_STORAGE_PIO_REFUSED;
    }
    struct pio_transfer transfer;
#ifndef VOS_STORAGE_TARGET
    transfer.bus = NULL;
#endif
    const enum pio_effect effect = vos_storage_pio_begin_bind(
        &transfer, device, mmio, block_bytes, block_count, completion_reads);
    return run_effects(&transfer, effect);
}

static enum vos_storage_pio_result run_command(
    struct vos_storage_pio_device *device, uint64_t command, uint64_t block,
    const uint8_t *input, uint8_t *output, size_t length)
{
    struct pio_transfer transfer;
    const enum pio_effect effect = vos_storage_pio_begin_command(
        &transfer, device, command, block, input, output, length);
    return run_effects(&transfer, effect);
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
#endif

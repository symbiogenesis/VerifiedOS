// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "vos_storage_pio.h"

#define CHECK(condition) do {                                              \
    if (!(condition)) {                                                    \
        fprintf(stderr, "%s:%d: %s\n", __func__, __LINE__, #condition);      \
        return 0;                                                          \
    }                                                                      \
} while (0)

#ifndef VOS_STORAGE_TARGET
struct transaction {
    int write;
    size_t offset;
    uint64_t value;
    int succeeds;
};

struct script {
    struct transaction events[64];
    size_t count;
    size_t observed;
    int mismatch;
};

static void add(struct script *script, int write, size_t offset, uint64_t value, int succeeds)
{
    script->events[script->count++] = (struct transaction){
        .write = write, .offset = offset, .value = value, .succeeds = succeeds,
    };
}

static const struct transaction *consume(struct script *script, int write, size_t word)
{
    if (script->observed < script->count) {
        const struct transaction *const next = &script->events[script->observed++];
        if (next->write == write && next->offset == 8u * word) {
            return next;
        }
    }
    script->mismatch = 1;
    return NULL;
}

static int load(void *context, size_t word, uint64_t *value)
{
    const struct transaction *const next = consume(context, 0, word);
    if (next == NULL || !next->succeeds) {
        return 0;
    }
    *value = next->value;
    return 1;
}

static int store(void *context, size_t word, uint64_t value)
{
    struct script *const script = context;
    const struct transaction *const next = consume(script, 1, word);
    if (next == NULL || next->value != value) {
        script->mismatch = 1;
        return 0;
    }
    return next->succeeds;
}

static int complete(const struct script *script)
{
    return script->observed == script->count && !script->mismatch;
}

static enum vos_storage_pio_result bind_script(struct vos_storage_pio_device *device,
                                               struct script *script,
                                               size_t block_bytes, uint64_t block_count)
{
    const struct vos_storage_pio_bus bus = {.context = script, .load = load, .store = store};
    return vos_storage_pio_bind(device, &bus, block_bytes, block_count, 2u);
}

static void expect_bind(struct script *script, uint64_t block_bytes, uint64_t count)
{
    add(script, 0, 0x00u, 1u, 1);
    add(script, 0, 0x08u, block_bytes, 1);
    add(script, 0, 0x10u, count, 1);
    add(script, 0, 0x18u, 0u, 1);
}

static uint64_t expected_word(size_t word)
{
    return UINT64_C(0x8007060504030201) + word * UINT64_C(0x0101010101010101);
}

static int check_commands(size_t block_bytes, int io_error)
{
    const uint64_t count = 8192u / block_bytes;
    const uint64_t block = count - 1u;
    struct script script = {0};
    struct vos_storage_pio_device device = {0};
    uint8_t input[128], output[128];
    for (size_t i = 0u; i < sizeof(input); ++i) {
        const size_t word_offset = i % 8u;
        input[i] = (uint8_t)((word_offset == 7u ? 128u : word_offset + 1u) + i / 8u);
    }
    memset(output, 0xff, sizeof(output));
    expect_bind(&script, block_bytes, count);
    CHECK(bind_script(&device, &script, block_bytes, count) == VOS_STORAGE_PIO_OK);
    CHECK(complete(&script));
    CHECK(vos_storage_pio_read(&device, count, output, block_bytes) == VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_read(&device, UINT64_C(0x100000000), output, block_bytes) ==
          VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_write(&device, block, input, block_bytes - 1u) == VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_write(&device, block, NULL, block_bytes) == VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_read(&device, block, NULL, block_bytes) == VOS_STORAGE_PIO_REFUSED);
    CHECK(complete(&script));

    add(&script, 0, 0x18u, 0u, 1);
    add(&script, 1, 0x28u, block, 1);
    for (size_t word = 0u; word < block_bytes / 8u; ++word) {
        add(&script, 1, 0x100u + 8u * word, expected_word(word), 1);
    }
    add(&script, 1, 0x30u, 2u, 1);
    add(&script, 0, 0x18u, 1u, 1);
    add(&script, 0, 0x18u, io_error ? 3u : 2u, 1);
    if (io_error) {
        add(&script, 0, 0x20u, 4u, 1);
    }
    add(&script, 1, 0x38u, 1u, 1);
    CHECK(vos_storage_pio_write(&device, block, input, block_bytes) ==
          (io_error ? VOS_STORAGE_PIO_IO_ERROR : VOS_STORAGE_PIO_OK));
    CHECK(complete(&script));

    add(&script, 0, 0x18u, 0u, 1);
    add(&script, 1, 0x28u, 0u, 1);
    add(&script, 1, 0x30u, 1u, 1);
    add(&script, 0, 0x18u, 2u, 1);
    for (size_t word = 0u; word < block_bytes / 8u; ++word) {
        add(&script, 0, 0x100u + 8u * word, expected_word(word), 1);
    }
    add(&script, 1, 0x38u, 1u, 1);
    CHECK(vos_storage_pio_read(&device, 0u, output, block_bytes) == VOS_STORAGE_PIO_OK);
    CHECK(complete(&script));
    CHECK(memcmp(output, input, block_bytes) == 0);
    for (size_t i = block_bytes; i < sizeof(output); ++i) {
        CHECK(output[i] == 0xffu);
    }

    add(&script, 0, 0x18u, 0u, 1);
    add(&script, 1, 0x30u, 3u, 1);
    add(&script, 0, 0x18u, 2u, 1);
    add(&script, 1, 0x38u, 1u, 1);
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_OK);
    CHECK(complete(&script));
    return 1;
}

static int check_read_failure(enum vos_storage_pio_result wanted, int fail_ack)
{
    struct script script = {0};
    struct vos_storage_pio_device device = {0};
    const uint8_t marker[16] = {0x40u, 0xffu, 0x8au, 0x01u};
    uint8_t output[16];
    memcpy(output, marker, sizeof(output));
    expect_bind(&script, sizeof(output), 2u);
    CHECK(bind_script(&device, &script, sizeof(output), 2u) == VOS_STORAGE_PIO_OK);
    add(&script, 0, 0x18u, 0u, 1);
    add(&script, 1, 0x28u, 1u, 1);
    add(&script, 1, 0x30u, 1u, 1);
    if (wanted == VOS_STORAGE_PIO_TIMEOUT) {
        add(&script, 0, 0x18u, 1u, 1);
        add(&script, 0, 0x18u, 1u, 1);
    } else if (wanted == VOS_STORAGE_PIO_PROTOCOL_ERROR || wanted == VOS_STORAGE_PIO_IO_ERROR) {
        add(&script, 0, 0x18u, 3u, 1);
        add(&script, 0, 0x20u, wanted == VOS_STORAGE_PIO_IO_ERROR ? 4u : 7u, 1);
        if (wanted == VOS_STORAGE_PIO_IO_ERROR) {
            add(&script, 1, 0x38u, 1u, 1);
        }
    } else {
        add(&script, 0, 0x18u, 2u, 1);
        add(&script, 0, 0x100u, expected_word(0u), 1);
        add(&script, 0, 0x108u, expected_word(1u), fail_ack);
        if (fail_ack) {
            add(&script, 1, 0x38u, 1u, 0);
        }
    }
    CHECK(vos_storage_pio_read(&device, 1u, output, sizeof(output)) == wanted);
    CHECK(complete(&script));
    CHECK(memcmp(output, marker, sizeof(output)) == 0);
    if (wanted != VOS_STORAGE_PIO_IO_ERROR) {
        CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_RESET_REQUIRED);
        CHECK(complete(&script));
    }
    return 1;
}

static int check_binding(void)
{
    struct script script = {0};
    struct vos_storage_pio_device device = {0};
    CHECK(bind_script(&device, &script, 129u, 64u) == VOS_STORAGE_PIO_REFUSED);
    CHECK(bind_script(&device, &script, 8u, 0u) == VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_REFUSED);
    CHECK(complete(&script));
    expect_bind(&script, 64u, 64u);
    CHECK(bind_script(&device, &script, 128u, 64u) == VOS_STORAGE_PIO_PROTOCOL_ERROR);
    CHECK(complete(&script));
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_REFUSED);
    CHECK(complete(&script));
    return 1;
}
#endif

static int check_mmio_binding(void)
{
    struct vos_storage_pio_device device = {0};
    volatile uint64_t registers[48] = {[0] = 1u, [1] = 128u, [2] = 64u};
    struct vos_storage_pio_mmio mmio = {.words = registers, .word_count = 47u};
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_REFUSED);
    CHECK(vos_storage_pio_bind_mmio(&device, &mmio, 128u, 64u, 2u) == VOS_STORAGE_PIO_REFUSED);
    mmio.word_count = 48u;
    CHECK(vos_storage_pio_bind_mmio(&device, &mmio, 128u, 65u, 2u) ==
          VOS_STORAGE_PIO_PROTOCOL_ERROR);
    CHECK(vos_storage_pio_bind_mmio(&device, &mmio, 128u, 64u, 2u) == VOS_STORAGE_PIO_OK);
    CHECK(vos_storage_pio_bind_mmio(&device, &mmio, 64u, 64u, 2u) ==
          VOS_STORAGE_PIO_PROTOCOL_ERROR);
    CHECK(device.block_bytes == 128u && device.block_count == 64u);
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_PROTOCOL_ERROR);
    CHECK(registers[6] == 3u && registers[5] == 0u && registers[7] == 0u);
    CHECK(vos_storage_pio_flush(&device) == VOS_STORAGE_PIO_RESET_REQUIRED);
    CHECK(vos_storage_pio_bind_mmio(&device, &mmio, 128u, 64u, 1u) == VOS_STORAGE_PIO_OK);
    uint8_t block[128] = {[0] = 0x01u, [7] = 0x82u, [127] = 0xf3u};
    CHECK(vos_storage_pio_write(&device, 63u, block, sizeof(block)) ==
          VOS_STORAGE_PIO_PROTOCOL_ERROR);
    CHECK(registers[5] == 63u && registers[6] == 2u && registers[7] == 0u);
    CHECK(registers[32] == UINT64_C(0x8200000000000001));
    CHECK(registers[47] == UINT64_C(0xf300000000000000));
    return 1;
}

int main(void)
{
    if (!check_mmio_binding()) {
        return 1;
    }
#ifndef VOS_STORAGE_TARGET
    if (!check_binding() || !check_commands(128u, 0) || !check_commands(64u, 1) ||
        !check_read_failure(VOS_STORAGE_PIO_TIMEOUT, 0) ||
        !check_read_failure(VOS_STORAGE_PIO_PROTOCOL_ERROR, 0) ||
        !check_read_failure(VOS_STORAGE_PIO_IO_ERROR, 0) ||
        !check_read_failure(VOS_STORAGE_PIO_TRANSPORT_ERROR, 0) ||
        !check_read_failure(VOS_STORAGE_PIO_TRANSPORT_ERROR, 1)) {
        return 1;
    }
#endif
    return 0;
}

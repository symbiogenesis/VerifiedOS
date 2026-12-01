// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_STORAGE_PIO_H
#define VOS_STORAGE_PIO_H

#include <stddef.h>
#include <stdint.h>

enum vos_storage_pio_result {
    VOS_STORAGE_PIO_OK,
    VOS_STORAGE_PIO_REFUSED,
    VOS_STORAGE_PIO_IO_ERROR,
    VOS_STORAGE_PIO_TRANSPORT_ERROR,
    VOS_STORAGE_PIO_PROTOCOL_ERROR,
    VOS_STORAGE_PIO_TIMEOUT,
    VOS_STORAGE_PIO_RESET_REQUIRED
};

#ifndef VOS_STORAGE_TARGET
/* Native controls supply successful full-width accesses. Word indices are
 * relative to the aperture. The context remains live until the binding is
 * discarded. */
struct vos_storage_pio_bus {
    void *context;
    int (*load)(void *context, size_t word, uint64_t *value);
    int (*store)(void *context, size_t word, uint64_t value);
};
#endif

struct vos_storage_pio_mmio {
    volatile uint64_t *words;
    size_t word_count;
};

struct vos_storage_pio_device {
#ifndef VOS_STORAGE_TARGET
    struct vos_storage_pio_bus bus;
#endif
    const struct vos_storage_pio_mmio *mmio;
    size_t block_bytes;
    uint64_t block_count;
    uint32_t completion_reads;
    uint32_t requires_reset;
};

/* Bind an idle device to its expected geometry and positive polling budget
 * after each command store. The supplied transport, binding and data buffers are
 * disjoint. A failed bind preserves the supplied binding. Direct MMIO uses
 * the caller's aligned device capability and preserves architectural faults.
 * Its aperture descriptor remains live until the binding is discarded. */
#ifndef VOS_STORAGE_TARGET
enum vos_storage_pio_result vos_storage_pio_bind(
    struct vos_storage_pio_device *device, const struct vos_storage_pio_bus *bus,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads);
#endif
enum vos_storage_pio_result vos_storage_pio_bind_mmio(
    struct vos_storage_pio_device *device, struct vos_storage_pio_mmio *mmio,
    size_t block_bytes, uint64_t block_count, uint32_t completion_reads);

/* The service supplies an exact block buffer. Failure leaves read output
 * intact. Device IO error may accompany a torn write. Timeout, transport and
 * protocol failures stop commands until the owner resets the device, rebinds
 * and recovers the persistent bytes. No operation retries a command. */
enum vos_storage_pio_result vos_storage_pio_read(
    struct vos_storage_pio_device *device, uint64_t block, uint8_t *bytes, size_t length);
enum vos_storage_pio_result vos_storage_pio_write(
    struct vos_storage_pio_device *device, uint64_t block, const uint8_t *bytes, size_t length);
enum vos_storage_pio_result vos_storage_pio_flush(struct vos_storage_pio_device *device);

#endif

// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include <pthread.h>

#ifdef NDEBUG
#error The bounded concurrency harness requires active assertions
#endif

#include "../src/copy_service.c"

enum campaign {
    WAKE_RACE,
    WAKE_BEFORE,
    WAKE_AFTER,
    TRANSFER_WRAP,
    TRANSFER_UNARMED
};

#ifndef VOS_COPY_CAMPAIGN
#define VOS_COPY_CAMPAIGN WAKE_RACE
#endif

#ifdef VOS_COPY_WITNESS
extern void __VERIFIER_assume(int condition);
#endif

static vos_copy_ring ring;
static uint32_t pending;
static int quiet;
static uint32_t transferred;
static uint32_t first_request;
static uint32_t new_request;
static uint32_t request_count;

static void submit(uint32_t request)
{
    const uint8_t payload[] = {(uint8_t)request, (uint8_t)(request ^ 0x5au)};
    uint32_t signal = 2;
    assert(vos_copy_submit(&ring, VOS_COPY_GENERATION, request, 0,
                           payload, sizeof payload, sizeof payload, &signal));
    assert(signal <= 1);
    if (signal != 0) pending = 1;
}

static int take(uint32_t expected)
{
    uint8_t bytes[] = {0, 0, 0xff};
    size_t length = 0;
    uint32_t request = 0;
    if (!vos_copy_take(&ring, bytes, sizeof bytes - 1, &length, &request)) return 0;
    assert(request == expected);
    assert(length == sizeof bytes - 1);
    assert(bytes[0] == (uint8_t)expected);
    assert(bytes[1] == (uint8_t)(expected ^ 0x5au));
    assert(bytes[2] == 0xff);
    return 1;
}

static void *produce(void *arg)
{
    (void)arg;
    submit(new_request);
    return NULL;
}

static void *prepare_sleep(void *arg)
{
    (void)arg;
    quiet = vos_copy_prepare_sleep(&ring);
    return NULL;
}

static void *consume(void *arg)
{
    (void)arg;
    for (; transferred < request_count; ++transferred)
        if (!take(first_request + transferred)) break;
    return NULL;
}

static void wakeup(enum campaign campaign)
{
    pthread_t producer, consumer;
    new_request = 101;
    if (campaign == WAKE_AFTER) {
        assert(pthread_create(&consumer, NULL, prepare_sleep, NULL) == 0);
        assert(pthread_join(consumer, NULL) == 0);
        assert(pthread_create(&producer, NULL, produce, NULL) == 0);
        assert(pthread_join(producer, NULL) == 0);
        assert(quiet && pending);
    } else {
        assert(pthread_create(&producer, NULL, produce, NULL) == 0);
        if (campaign == WAKE_BEFORE) assert(pthread_join(producer, NULL) == 0);
        assert(pthread_create(&consumer, NULL, prepare_sleep, NULL) == 0);
        assert(pthread_join(consumer, NULL) == 0);
        if (campaign == WAKE_RACE) assert(pthread_join(producer, NULL) == 0);
    }
    /* Main observes both results only after both participants have terminated.
     * A returned signal stays pending for this fixture's single wake attempt. */
    const int outstanding = vos_copy_index_load(&ring.produced) != vos_copy_index_load(&ring.consumed);
    assert(!quiet || !outstanding || pending);
    if (campaign == WAKE_BEFORE) assert(!quiet && !pending);
    assert(outstanding);
    assert(take(new_request));
#ifdef VOS_COPY_WITNESS
    if (campaign == WAKE_RACE) __VERIFIER_assume(!quiet && pending);
#endif
}

static void transfer(enum campaign campaign)
{
    first_request = VOS_COPY_CAPACITY + 1;
    request_count = 1;
    if (campaign == TRANSFER_WRAP) {
        /* At quiescence the two equal wire indices describe an empty ring.
         * Move that position back one lap from the last two wire indices.
         * Actual API calls reclaim each slot before either endpoint starts. */
        const uint32_t base = VOS_COPY_INDEX_SPAN - VOS_COPY_CAPACITY - 2;
        vos_copy_index_store(&ring.produced, base);
        vos_copy_index_store(&ring.consumed, base);
        for (uint32_t request = 1; request < first_request; ++request) {
            submit(request);
            assert(take(request));
            assert(ring.slots[(base + request - 1) % VOS_COPY_CAPACITY].life.state
                   == VOS_COPY_RECLAIMED);
        }
        submit(first_request);
        assert(vos_copy_index_load(&ring.produced) == VOS_COPY_INDEX_SPAN - 1);
        request_count = 2;
    }
    new_request = first_request + request_count - 1;
    pthread_t producer, consumer;
    assert(pthread_create(&producer, NULL, produce, NULL) == 0);
    assert(pthread_create(&consumer, NULL, consume, NULL) == 0);
    assert(pthread_join(consumer, NULL) == 0);
    assert(pthread_join(producer, NULL) == 0);
    /* The consuming read above has no additional synchronization with
     * publication. Finish any remaining takes after the observation joins. */
    for (uint32_t i = transferred; i < request_count; ++i)
        assert(take(first_request + i));
    assert(!take(new_request + 1));
    const uint32_t expected = campaign == TRANSFER_WRAP ? 0 : 1;
    assert(vos_copy_index_load(&ring.produced) == expected);
    assert(vos_copy_index_load(&ring.consumed) == expected);
    const uint32_t slot = campaign == TRANSFER_WRAP ? VOS_COPY_CAPACITY - 1 : 0;
    assert(ring.slots[slot].life.state == VOS_COPY_RECLAIMED);
    assert(ring.slots[slot].life.readers == 0);
    assert(!pending);
#ifdef VOS_COPY_WITNESS
    __VERIFIER_assume(transferred == request_count);
#endif
}

int main(void)
{
    vos_copy_init(&ring);
    const enum campaign campaign = VOS_COPY_CAMPAIGN;
    if (campaign == TRANSFER_WRAP || campaign == TRANSFER_UNARMED)
        transfer(campaign);
    else
        wakeup(campaign);
    return 0;
}

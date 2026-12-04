// SPDX-License-Identifier: Apache-2.0
#include "vos_dma_service.h"
#include "dma_service_config.h"
#include "vos_dma_stream_to_device.h"

#include <inttypes.h>
#include <stdio.h>

enum event {
    FILL, OVERFLOW, SUBMIT, ACCEPT, BEFORE_COMMIT, AT_COMMIT, CANCEL,
    COMPLETE, RECLAIM, STALE_RESET, RESET, INVALIDATE_WINDOW
};

enum ticket_name { ORIGINAL, REUSED, RESTARTED, FOLLOWING, TICKET_COUNT };
enum terminal { NO_REPLY, OK_REPLY, CANCELLED_REPLY, REFUSED_REPLY };

struct step {
    const char *name;
    enum event event;
    enum ticket_name ticket;
    int result;
    enum terminal terminal;
    vos_dma_slot_state state;
    uint32_t occupancy;
};

static const struct step script[] = {
    { "fill", FILL, ORIGINAL, VOS_DMA_STATUS_OK, NO_REPLY, VOS_DMA_SUBMITTED, VOS_DMA_CAPACITY },
    { "full", OVERFLOW, ORIGINAL, VOS_DMA_STATUS_RESOURCE_EXHAUSTED, NO_REPLY,
      VOS_DMA_SUBMITTED, VOS_DMA_CAPACITY },
    { "accept original", ACCEPT, ORIGINAL, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "advance before commit", BEFORE_COMMIT, ORIGINAL, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "cancel before commit", CANCEL, ORIGINAL, VOS_DMA_CANCELED, CANCELLED_REPLY,
      VOS_DMA_TERMINAL, VOS_DMA_CAPACITY },
    { "duplicate after cancel", COMPLETE, ORIGINAL, VOS_DMA_STATUS_INVALID, NO_REPLY,
      VOS_DMA_TERMINAL, VOS_DMA_CAPACITY },
    { "reclaim original", RECLAIM, ORIGINAL, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_RECLAIMED, VOS_DMA_CAPACITY - 1U },
    { "reuse slot and ID", SUBMIT, REUSED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_SUBMITTED, VOS_DMA_CAPACITY },
    { "accept reused", ACCEPT, REUSED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "late completion after slot reuse", COMPLETE, ORIGINAL, VOS_DMA_STATUS_REFUSED, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "advance to commit", AT_COMMIT, REUSED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "refuse regressive progress", BEFORE_COMMIT, REUSED, VOS_DMA_STATUS_INVALID, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "cancel at commit", CANCEL, REUSED, VOS_DMA_TOO_LATE, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "refuse stale reset", STALE_RESET, REUSED, 0, NO_REPLY,
      VOS_DMA_ACCEPTED, VOS_DMA_CAPACITY },
    { "restart with live work", RESET, REUSED, 1, NO_REPLY, VOS_DMA_FREE, 0U },
    { "submit after restart", SUBMIT, RESTARTED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_SUBMITTED, 1U },
    { "accept after restart", ACCEPT, RESTARTED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_ACCEPTED, 1U },
    { "late completion after restart", COMPLETE, REUSED, VOS_DMA_STATUS_REFUSED, NO_REPLY,
      VOS_DMA_ACCEPTED, 1U },
    { "late cancellation after restart", CANCEL, REUSED, VOS_DMA_NOT_LIVE, NO_REPLY,
      VOS_DMA_ACCEPTED, 1U },
    { "complete replacement", COMPLETE, RESTARTED, VOS_DMA_STATUS_OK, OK_REPLY,
      VOS_DMA_TERMINAL, 1U },
    { "duplicate after completion", COMPLETE, RESTARTED, VOS_DMA_STATUS_INVALID, NO_REPLY,
      VOS_DMA_TERMINAL, 1U },
    { "reuse ID before reclaim", SUBMIT, FOLLOWING, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_SUBMITTED, 2U },
    { "cancel terminal ticket with a reused ID", CANCEL, RESTARTED, VOS_DMA_NOT_LIVE, NO_REPLY,
      VOS_DMA_TERMINAL, 2U },
    { "reclaim replacement", RECLAIM, RESTARTED, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_RECLAIMED, 1U },
    { "invalidate submitted window", INVALIDATE_WINDOW, FOLLOWING, 0, NO_REPLY,
      VOS_DMA_SUBMITTED, 1U },
    { "refuse invalidated window", ACCEPT, FOLLOWING, VOS_DMA_STATUS_REFUSED, REFUSED_REPLY,
      VOS_DMA_TERMINAL, 1U },
    { "reclaim refused work", RECLAIM, FOLLOWING, VOS_DMA_STATUS_OK, NO_REPLY,
      VOS_DMA_RECLAIMED, 0U }
};

static const uint32_t reused_id = 42U;
static vos_dma_slot slots[VOS_DMA_CAPACITY];
static vos_dma_buffer_ref segment_slots[VOS_DMA_CAPACITY * VOS_DMA_MAX_SEGMENTS];

static vos_dma_status submit(
    vos_dma_ring *ring, uint32_t request_id, vos_dma_submit_result *result,
    vos_dma_stream_to_device_ticket *ticket)
{
    const vos_dma_buffer_ref segment = {
        .length = 1U, .direction = VOS_DMA_DIR_TO_SERVER,
        .content = VOS_DMA_CONTENT_OPAQUE_BYTES
    };
    const vos_dma_stream_to_device_request request = {
        .generation = ring->generation, .request_id = request_id,
        .transfer_length = segment.length, .segments = &segment, .segment_count = 1U
    };
    return vos_dma_stream_to_device_submit(ring, &request, result, ticket);
}

static int empty_ticket(const vos_dma_stream_to_device_ticket *ticket)
{
    return ticket->slot_index == 0U && ticket->generation == 0U
        && ticket->request_id == 0U && ticket->incarnation == 0U;
}

static int reply_matches(
    enum terminal terminal, const vos_dma_stream_to_device_ticket *ticket,
    const vos_dma_stream_to_device_reply *reply)
{
    if (terminal == NO_REPLY) {
        return reply->ready == 0U && reply->generation == 0U && reply->request_id == 0U
            && reply->status == VOS_DMA_STATUS_OK;
    }
    const vos_dma_status statuses[] = {
        [OK_REPLY] = VOS_DMA_STATUS_OK, [CANCELLED_REPLY] = VOS_DMA_STATUS_CANCELLED,
        [REFUSED_REPLY] = VOS_DMA_STATUS_REFUSED
    };
    return reply->ready == 1U && reply->generation == ticket->generation
        && reply->request_id == ticket->request_id && reply->status == statuses[terminal];
}

static int replay(vos_dma_ring *ring, vos_dma_session_cap *window)
{
    const vos_dma_op_spec *op = &ring->config->ops[VOS_DMA_OP_STREAM_TO_DEVICE];
    vos_dma_stream_to_device_ticket tickets[TICKET_COUNT] = {0};
    uint32_t generation = ring->generation;
    for (size_t i = 0U; i < sizeof(script) / sizeof(script[0]); ++i) {
        const struct step *step = &script[i];
        vos_dma_stream_to_device_ticket *ticket = &tickets[step->ticket];
        vos_dma_stream_to_device_reply reply = {0};
        const vos_dma_stream_to_device_reply sentinel = {
            .ready = 1U, .generation = UINT32_MAX, .request_id = UINT32_MAX,
            .status = VOS_DMA_STATUS_INVALID
        };
        vos_dma_submit_result submit_result = VOS_DMA_SUBMIT_WOULD_BLOCK;
        int result = 0;
        int side_effects_ok = 1;
        switch (step->event) {
        case FILL:
            for (uint32_t offset = 0U; offset < VOS_DMA_CAPACITY; ++offset) {
                vos_dma_stream_to_device_ticket filled = {0};
                result = (int)submit(ring, reused_id + offset, &submit_result, &filled);
                if (result != (int)VOS_DMA_STATUS_OK || submit_result != VOS_DMA_SUBMIT_ENQUEUED) {
                    side_effects_ok = 0;
                    break;
                }
                if (offset == 0U) {
                    *ticket = filled;
                }
            }
            break;
        case OVERFLOW: {
            vos_dma_stream_to_device_ticket overflow = *ticket;
            const uint32_t produced = ring->produced;
            const uint32_t consumed = ring->consumed;
            submit_result = VOS_DMA_SUBMIT_ENQUEUED;
            result = (int)submit(ring, 1U, &submit_result, &overflow);
            side_effects_ok = submit_result == VOS_DMA_SUBMIT_WOULD_BLOCK && empty_ticket(&overflow)
                && ring->produced == produced && ring->consumed == consumed;
            break;
        }
        case SUBMIT:
            result = (int)submit(ring, reused_id, &submit_result, ticket);
            side_effects_ok = submit_result == VOS_DMA_SUBMIT_ENQUEUED
                && ticket->generation == generation && ticket->request_id == reused_id
                && ticket->incarnation != 0U;
            if (step->ticket == REUSED) {
                side_effects_ok = side_effects_ok
                    && ticket->slot_index == tickets[ORIGINAL].slot_index
                    && ticket->incarnation != tickets[ORIGINAL].incarnation;
            } else if (step->ticket == RESTARTED) {
                side_effects_ok = side_effects_ok
                    && ticket->slot_index == tickets[REUSED].slot_index
                    && ticket->generation != tickets[REUSED].generation;
            }
            break;
        case ACCEPT:
            reply = sentinel;
            result = (int)vos_dma_stream_to_device_accept(ring, ticket, &reply);
            break;
        case BEFORE_COMMIT:
            result = (int)vos_dma_stream_to_device_progress(ring, ticket, op->commit_index - 1U);
            break;
        case AT_COMMIT:
            result = (int)vos_dma_stream_to_device_progress(ring, ticket, op->commit_index);
            break;
        case CANCEL:
            reply = sentinel;
            result = (int)vos_dma_stream_to_device_cancel(ring, ticket, &reply);
            break;
        case COMPLETE:
            reply = sentinel;
            result = (int)vos_dma_stream_to_device_complete(ring, ticket, VOS_DMA_STATUS_OK, &reply);
            break;
        case RECLAIM:
            result = (int)vos_dma_stream_to_device_reclaim(ring, ticket);
            break;
        case STALE_RESET:
            result = vos_dma_stream_to_device_reset(ring, generation - 1U, 1U, op->quiescence_bound);
            break;
        case RESET:
            result = vos_dma_stream_to_device_reset(ring, generation, 1U, op->quiescence_bound);
            ++generation;
            break;
        case INVALIDATE_WINDOW:
            window->valid = 0U;
            break;
        }
        if (ticket->slot_index >= VOS_DMA_CAPACITY) {
            fprintf(stderr, "DMA replay step %s returned an out-of-range ticket\n", step->name);
            return 1;
        }
        const vos_dma_slot *slot = &slots[ticket->slot_index];
        const uint32_t occupancy = vos_dma_occupancy(ring);
        const uint32_t held = vos_dma_held_capabilities(ring, ticket->slot_index);
        const uint32_t expected_held = step->state == VOS_DMA_ACCEPTED ? op->held_capabilities : 0U;
        printf("%s | result=%d reply=%u/%" PRIu32 "/%" PRIu32 "/%u state=%u held=%" PRIu32
               " occupancy=%" PRIu32 " generation=%" PRIu32 "\n",
               step->name, result, (unsigned)reply.ready, reply.generation, reply.request_id,
               (unsigned)reply.status, (unsigned)slot->state, held, occupancy, ring->generation);
        if (result != step->result || !reply_matches(step->terminal, ticket, &reply)
            || slot->state != step->state || held != expected_held || occupancy != step->occupancy
            || ring->generation != generation || !side_effects_ok) {
            fprintf(stderr, "DMA replay first divergence at step %s\n", step->name);
            return 1;
        }
    }
    return 0;
}

int main(void)
{
    const vos_dma_config config = vos_dma_reference_config();
    vos_dma_session_cap window = {
        .permission = VOS_DMA_PERM_LOAD, .capability_bytes = VOS_DMA_SEGMENT_MAX_BYTES,
        .valid = 1U
    };
    vos_dma_ring ring = {0};
    if (!vos_dma_init(&ring, &config, slots, VOS_DMA_CAPACITY, segment_slots,
                      VOS_DMA_MAX_SEGMENTS, &window, 1U)) {
        fprintf(stderr, "DMA replay could not initialize the ring\n");
        return 1;
    }
    return replay(&ring, &window);
}

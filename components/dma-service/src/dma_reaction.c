// SPDX-License-Identifier: Apache-2.0
#include "vos_dma_stream_to_device.h"

static vos_dma_slot *matched_slot(
    vos_dma_ring *ring, const vos_dma_stream_to_device_ticket *ticket)
{
    if (ring == NULL || ring->config == NULL || ring->slots == NULL
        || ticket == NULL || ticket->incarnation == 0U
        || ticket->generation != ring->generation
        || ticket->slot_index >= ring->config->capacity) {
        return NULL;
    }
    vos_dma_slot *slot = &ring->slots[ticket->slot_index];
    if (slot->op != VOS_DMA_STREAM_TO_DEVICE_OP
        || slot->generation != ticket->generation
        || slot->request_id != ticket->request_id
        || slot->incarnation != ticket->incarnation
        || slot->state < VOS_DMA_SUBMITTED || slot->state > VOS_DMA_TERMINAL) {
        return NULL;
    }
    return slot;
}

static void terminal_reply(
    const vos_dma_slot *slot, vos_dma_stream_to_device_reply *reply)
{
    *reply = (vos_dma_stream_to_device_reply){
        .ready = 1U,
        .generation = slot->generation,
        .request_id = slot->request_id,
        .status = slot->completion_status
    };
}

vos_dma_status vos_dma_stream_to_device_submit(
    vos_dma_ring *ring,
    const vos_dma_stream_to_device_request *request,
    vos_dma_submit_result *result,
    vos_dma_stream_to_device_ticket *ticket)
{
    if (result != NULL) {
        *result = VOS_DMA_SUBMIT_WOULD_BLOCK;
    }
    if (ticket == NULL) {
        return VOS_DMA_STATUS_INVALID;
    }
    *ticket = (vos_dma_stream_to_device_ticket){0};
    if (ring == NULL || request == NULL) {
        return VOS_DMA_STATUS_INVALID;
    }
    if (ring->last_incarnation == UINT64_MAX) {
        return VOS_DMA_STATUS_RESOURCE_EXHAUSTED;
    }
    const vos_dma_descriptor descriptor = {
        .op = VOS_DMA_STREAM_TO_DEVICE_OP,
        .request_id = request->request_id,
        .generation = request->generation,
        .window_index = request->window_index,
        .transfer_length = request->transfer_length,
        .segments = request->segments,
        .segment_count = request->segment_count
    };
    uint32_t slot_index = 0U;
    const vos_dma_status status = vos_dma_submit(ring, &descriptor, result, &slot_index);
    if (status == VOS_DMA_STATUS_OK) {
        ring->last_incarnation += 1U;
        vos_dma_slot *slot = &ring->slots[slot_index];
        slot->incarnation = ring->last_incarnation;
        *ticket = (vos_dma_stream_to_device_ticket){
            .slot_index = slot_index,
            .generation = slot->generation,
            .request_id = slot->request_id,
            .incarnation = slot->incarnation
        };
    }
    return status;
}

vos_dma_status vos_dma_stream_to_device_accept(
    vos_dma_ring *ring,
    const vos_dma_stream_to_device_ticket *ticket,
    vos_dma_stream_to_device_reply *reply)
{
    if (reply == NULL) {
        return VOS_DMA_STATUS_INVALID;
    }
    *reply = (vos_dma_stream_to_device_reply){0};
    vos_dma_slot *slot = matched_slot(ring, ticket);
    if (slot == NULL) {
        return VOS_DMA_STATUS_REFUSED;
    }
    const vos_dma_status status = vos_dma_accept(ring, ticket->slot_index);
    if (status == VOS_DMA_STATUS_REFUSED) {
        slot->completion_status = status;
        slot->state = VOS_DMA_TERMINAL;
        terminal_reply(slot, reply);
    }
    return status;
}

vos_dma_status vos_dma_stream_to_device_progress(
    vos_dma_ring *ring, const vos_dma_stream_to_device_ticket *ticket, uint32_t position)
{
    const vos_dma_slot *slot = matched_slot(ring, ticket);
    if (slot == NULL) {
        return VOS_DMA_STATUS_REFUSED;
    }
    if (ring->fail_stopped != 0U) {
        return VOS_DMA_STATUS_DEVICE_FAULT;
    }
    const vos_dma_op_spec *spec = &ring->config->ops[VOS_DMA_STREAM_TO_DEVICE_OP];
    if (slot->state != VOS_DMA_ACCEPTED
        || position < slot->position || position >= spec->cancel_points) {
        return VOS_DMA_STATUS_INVALID;
    }
    return vos_dma_advance_progress(ring, ticket->slot_index, position);
}

vos_dma_cancel_answer vos_dma_stream_to_device_cancel(
    vos_dma_ring *ring,
    const vos_dma_stream_to_device_ticket *ticket,
    vos_dma_stream_to_device_reply *reply)
{
    if (reply == NULL) {
        return VOS_DMA_NOT_LIVE;
    }
    *reply = (vos_dma_stream_to_device_reply){0};
    const vos_dma_slot *slot = matched_slot(ring, ticket);
    if (slot == NULL || (slot->state != VOS_DMA_SUBMITTED && slot->state != VOS_DMA_ACCEPTED)) {
        return VOS_DMA_NOT_LIVE;
    }
    const vos_dma_cancel_answer answer = vos_dma_cancel(ring, ticket->request_id, slot->position);
    if (answer == VOS_DMA_CANCELED) {
        terminal_reply(slot, reply);
    }
    return answer;
}

vos_dma_status vos_dma_stream_to_device_complete(
    vos_dma_ring *ring,
    const vos_dma_stream_to_device_ticket *ticket,
    vos_dma_status status,
    vos_dma_stream_to_device_reply *reply)
{
    if (reply == NULL) {
        return VOS_DMA_STATUS_INVALID;
    }
    *reply = (vos_dma_stream_to_device_reply){0};
    const vos_dma_slot *slot = matched_slot(ring, ticket);
    if (slot == NULL) {
        return VOS_DMA_STATUS_REFUSED;
    }
    if ((unsigned int)status > VOS_DMA_STATUS_RESOURCE_EXHAUSTED) {
        return VOS_DMA_STATUS_INVALID;
    }
    const vos_dma_status result = vos_dma_complete(ring, ticket->slot_index, status);
    if (result == VOS_DMA_STATUS_OK) {
        terminal_reply(slot, reply);
    }
    return result;
}

vos_dma_status vos_dma_stream_to_device_reclaim(
    vos_dma_ring *ring, const vos_dma_stream_to_device_ticket *ticket)
{
    if (matched_slot(ring, ticket) == NULL) {
        return VOS_DMA_STATUS_REFUSED;
    }
    return vos_dma_reclaim(ring, ticket->slot_index);
}

int vos_dma_stream_to_device_reset(
    vos_dma_ring *ring,
    uint32_t expected_generation,
    uint8_t dma_quiesced,
    uint32_t quiescence_elapsed)
{
    if (ring == NULL || expected_generation != ring->generation) {
        return 0;
    }
    return vos_dma_reset_session(ring, dma_quiesced, quiescence_elapsed);
}

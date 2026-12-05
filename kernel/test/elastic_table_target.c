// SPDX-License-Identifier: Apache-2.0
#define VOS_MAX_SLOTS 3u
#include "../src/executive.c"
#include "../src/elastic_table.c"

static void frame_init(struct vos_frame *frame)
{
  frame->major_frame = 250u;
  frame->phase_offset = 0u;
  frame->slot_count = 3u;
  frame->reserved_count = 1u;
  frame->slots[0] = (struct vos_slot){.offset = 0u, .width = 50u, .tenant = 10u};
  frame->slots[1] = (struct vos_slot){.offset = 50u, .width = 100u, .tenant = 20u,
                                    .period = 250u, .bound = 75u};
  frame->slots[2] = (struct vos_slot){.offset = 150u, .width = 100u, .tenant = 30u,
                                    .period = 250u, .bound = 75u};
}

int main(void)
{
  struct vos_frame base;
  frame_init(&base);
  struct vos_frame candidate = base;
  candidate.slots[1].tenant = 30u;
  candidate.slots[2].tenant = 20u;

  struct vos_elastic_table_exec table;
  if (vos_elastic_table_init(&table, &base, 0u) != VOS_ELASTIC_OK ||
      vos_elastic_table_stage_swap(&table, &candidate, 1u, 1) != VOS_ELASTIC_OK) {
    return 1;
  }

  candidate.slots[0].tenant = 20u;
  if (vos_elastic_table_stage_swap(&table, &candidate, 2u, 1) !=
      VOS_ELASTIC_ERR_NOT_PERMUTATION) {
    return 2;
  }
  candidate.slots[0].tenant = 10u;
  candidate.slots[2].tenant = 30u;
  if (vos_elastic_table_stage_swap(&table, &candidate, 2u, 1) !=
      VOS_ELASTIC_ERR_NOT_PERMUTATION) {
    return 3;
  }
  candidate.slots[2].tenant = 20u;
  candidate.slots[1].width = 90u;
  if (vos_elastic_table_stage_swap(&table, &candidate, 2u, 1) !=
      VOS_ELASTIC_ERR_NOT_PERMUTATION) {
    return 4;
  }
  candidate.slots[1].width = 100u;
  candidate.slots[1].offset = 150u;
  candidate.slots[2].offset = 50u;
  if (vos_elastic_table_stage_swap(&table, &candidate, 2u, 1) != VOS_ELASTIC_ERR_INVALID ||
      !table.has_pending_swap || table.pending_rung_index != 1u ||
      table.pending_frame.slots[1].offset != 50u || table.pending_frame.slots[1].width != 100u ||
      table.pending_frame.slots[0].tenant != 10u || table.pending_frame.slots[2].tenant != 20u) {
    return 5;
  }

  uint8_t swapped = 0u;
  if (vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || swapped ||
      table.exec.cursor != 1u || table.rung_index != 0u || table.active_frame.slots[1].tenant != 20u ||
      vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || swapped ||
      table.exec.cursor != 2u || table.rung_index != 0u || table.active_frame.slots[2].tenant != 30u) {
    return 6;
  }
  if (vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || !swapped ||
      table.exec.cursor != 0u || table.exec.frame_index != 1u || table.has_pending_swap ||
      table.rung_index != 1u || table.active_frame.slots[0].tenant != 10u ||
      table.active_frame.slots[1].tenant != 30u || table.active_frame.slots[2].tenant != 20u ||
      table.active_frame.slots[1].period != 250u || table.active_frame.slots[1].bound != 75u) {
    return 7;
  }

  candidate = base;
  candidate.slots[1].width = 90u;
  if (vos_elastic_table_stage_swap(&table, &candidate, 2u, 0) != VOS_ELASTIC_OK ||
      vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || swapped ||
      vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || swapped ||
      table.rung_index != 1u || table.active_frame.slots[1].width != 100u) {
    return 8;
  }
  table.exec.frame_index = UINT64_MAX;
  if (vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_ERR_CLOCK_HORIZON || swapped ||
      table.exec.cursor != 2u || table.exec.frame_index != UINT64_MAX ||
      table.rung_index != 1u || table.active_frame.slots[1].width != 100u ||
      table.pending_rung_index != 2u || !table.has_pending_swap) {
    return 9;
  }
  table.exec.frame_index = 1u;
  if (vos_elastic_table_advance(&table, &swapped) != VOS_ELASTIC_OK || !swapped ||
      table.exec.cursor != 0u || table.exec.frame_index != 2u || table.has_pending_swap ||
      table.rung_index != 2u || table.active_frame.slots[1].width != 90u) {
    return 10;
  }
  return 0;
}

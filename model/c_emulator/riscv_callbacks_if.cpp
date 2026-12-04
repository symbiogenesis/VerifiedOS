#include "riscv_callbacks_if.h"
#include "riscv_fast_ops.h"

// Default implementations that do nothing.

// Callback invoked before each step
void callbacks_if::pre_step_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] bool is_waiting) {
}

// Callback invoked after each step
void callbacks_if::post_step_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] bool is_waiting) {
}

void callbacks_if::fetch_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] sbits opcode) {
}

void callbacks_if::entropy_draw_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] bool available,
  [[maybe_unused]] uint64_t value
) {
}

void callbacks_if::mem_write_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] lbits value,
  [[maybe_unused]] bool tag
) {
}

void callbacks_if::mem_read_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] lbits value,
  [[maybe_unused]] bool tag
) {
}

void callbacks_if::mem_write_u64_callback(
  ModelImpl &model,
  const char *type,
  uint64_t paddr,
  int64_t width,
  uint64_t value,
  bool tag
) {
  if (!observes_mem_writes()) {
    return;
  }
  lbits bits_val;
  CREATE(lbits)(&bits_val);
  CONVERT_OF(lbits, fbits)(&bits_val, vos_mask_u64(value, width), static_cast<uint64_t>(width) * 8U, true);
  mem_write_callback(model, type, paddr, width, bits_val, tag);
  KILL(lbits)(&bits_val);
}

void callbacks_if::mem_read_u64_callback(
  ModelImpl &model,
  const char *type,
  uint64_t paddr,
  int64_t width,
  uint64_t value,
  bool tag
) {
  if (!observes_mem_reads()) {
    return;
  }
  lbits bits_val;
  CREATE(lbits)(&bits_val);
  CONVERT_OF(lbits, fbits)(&bits_val, vos_mask_u64(value, width), static_cast<uint64_t>(width) * 8U, true);
  mem_read_callback(model, type, paddr, width, bits_val, tag);
  KILL(lbits)(&bits_val);
}

void callbacks_if::mem_exception_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] uint64_t num_of_exception
) {
}

void callbacks_if::xreg_full_write_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const_sail_string abi_name,
  [[maybe_unused]] sbits reg,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
}

void callbacks_if::scr_full_write_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const_sail_string name,
  [[maybe_unused]] fbits scr,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
}

void callbacks_if::csr_full_write_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const_sail_string csr_name,
  [[maybe_unused]] unsigned reg,
  [[maybe_unused]] uint64_t value
) {
}

void callbacks_if::csr_full_read_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] const_sail_string csr_name,
  [[maybe_unused]] unsigned reg,
  [[maybe_unused]] uint64_t value
) {
}

void callbacks_if::vreg_write_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] unsigned reg,
  [[maybe_unused]] lbits value
) {
}

void callbacks_if::pc_write_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] uint64_t new_pc) {
}

void callbacks_if::redirect_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] uint64_t new_pc) {
}

void callbacks_if::trap_callback(
  [[maybe_unused]] ModelImpl &model,
  [[maybe_unused]] bool is_interrupt,
  [[maybe_unused]] fbits cause
) {
}

void callbacks_if::xret_callback([[maybe_unused]] ModelImpl &model, [[maybe_unused]] bool is_mret) {
}

void callbacks_if::instret_callback([[maybe_unused]] ModelImpl &model) {
}

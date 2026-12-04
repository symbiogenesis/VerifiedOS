#include "riscv_platform_if.h"

#include "rts.h"
#include "sail_riscv_model.h"

// We must provide default implementations so the automatically generated
// model_test() function can instantiate hart::Model.
//
// A better solution is to allow passing in `hart::Model&` to `model_test()`.
// See https://github.com/rems-project/sail/issues/1556

bool PlatformInterface::has_mem_read_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_fetch_mem_read_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_mem_write_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_mem_write_type_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_xreg_write_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_xreg_write_name_callbacks(unit) {
  return false;
}

bool PlatformInterface::has_fast_ram_fetch(unit) {
  return false;
}

bool PlatformInterface::fast_pma_access_ok(uint64_t, int64_t, int64_t) {
  return false;
}

bool PlatformInterface::fast_ram_access_ok(uint64_t, int64_t, int64_t) {
  return false;
}

uint64_t PlatformInterface::vos_read_ram_u32(uint64_t addr) {
  return (read_mem(addr) & UINT64_C(0xFF)) | ((read_mem(addr + UINT64_C(1)) & UINT64_C(0xFF)) << 8) |
         ((read_mem(addr + UINT64_C(2)) & UINT64_C(0xFF)) << 16) |
         ((read_mem(addr + UINT64_C(3)) & UINT64_C(0xFF)) << 24);
}

uint64_t PlatformInterface::vos_read_ram_u64(uint64_t addr, int64_t width) {
  uint64_t out = 0;
  for (int64_t i = 0; i < width; ++i) {
    out |= (read_mem(addr + static_cast<uint64_t>(i)) & UINT64_C(0xFF)) << (static_cast<unsigned>(i) * 8U);
  }
  return out;
}

unit PlatformInterface::vos_write_ram_u64(uint64_t addr, int64_t width, uint64_t value) {
  for (int64_t i = 0; i < width; ++i) {
    write_mem(addr + static_cast<uint64_t>(i), (value >> (static_cast<unsigned>(i) * 8U)) & UINT64_C(0xFF));
  }
  return UNIT;
}

bool PlatformInterface::vos_read_tag_for_paddr(uint64_t paddr) {
  return read_tag_bool(paddr >> 3U);
}

unit PlatformInterface::vos_write_tag_for_paddr(uint64_t paddr, bool tag) {
  write_tag_bool(paddr >> 3U, tag);
  return UNIT;
}

void PlatformInterface::decode_instruction_uncached(void *, uint64_t) {
}

unit PlatformInterface::fetch_callback([[maybe_unused]] sbits opcode) {
  return UNIT;
}

unit PlatformInterface::entropy_draw_begin_callback([[maybe_unused]] unit) {
  return UNIT;
}
uint64_t PlatformInterface::entropy_draw_value_callback(uint64_t value) {
  return value;
}

unit PlatformInterface::entropy_draw_callback([[maybe_unused]] bool available, [[maybe_unused]] uint64_t value) {
  return UNIT;
}

unit PlatformInterface::mem_write_callback(
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] lbits value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::mem_read_callback(
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] lbits value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::mem_write_u64_callback(
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::mem_read_u64_callback(
  [[maybe_unused]] const char *type,
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] int64_t width,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::mem_exception_callback(
  [[maybe_unused]] uint64_t paddr,
  [[maybe_unused]] uint64_t num_of_exception
) {
  return UNIT;
}

unit PlatformInterface::xreg_full_write_callback(
  [[maybe_unused]] const_sail_string abi_name,
  [[maybe_unused]] sbits reg,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::scr_full_write_callback(
  [[maybe_unused]] const_sail_string name,
  [[maybe_unused]] fbits scr,
  [[maybe_unused]] uint64_t value,
  [[maybe_unused]] bool tag
) {
  return UNIT;
}

unit PlatformInterface::csr_full_write_callback(
  [[maybe_unused]] const_sail_string csr_name,
  [[maybe_unused]] unsigned reg,
  [[maybe_unused]] uint64_t value
) {
  return UNIT;
}

unit PlatformInterface::csr_full_read_callback(
  [[maybe_unused]] const_sail_string csr_name,
  [[maybe_unused]] unsigned reg,
  [[maybe_unused]] uint64_t value
) {
  return UNIT;
}

unit PlatformInterface::vreg_write_callback([[maybe_unused]] unsigned reg, [[maybe_unused]] lbits value) {
  return UNIT;
}

unit PlatformInterface::pc_write_callback([[maybe_unused]] uint64_t new_pc) {
  return UNIT;
}

unit PlatformInterface::redirect_callback([[maybe_unused]] uint64_t new_pc) {
  return UNIT;
}

unit PlatformInterface::trap_callback([[maybe_unused]] bool is_interrupt, [[maybe_unused]] fbits cause) {
  return UNIT;
}

unit PlatformInterface::xret_callback([[maybe_unused]] bool is_mret) {
  return UNIT;
}

unit PlatformInterface::instret_callback(unit) {
  return UNIT;
}

unit PlatformInterface::plat_term_write(mach_bits) {
  return UNIT;
}

bool PlatformInterface::blkdev_host_persist(
  [[maybe_unused]] uint64_t kind,
  [[maybe_unused]] uint64_t offset,
  [[maybe_unused]] uint64_t length
) {
  return true;
}

bool PlatformInterface::sys_enable_experimental_extensions(unit) {
  return true;
}

bool PlatformInterface::blkdev_host_trace_enabled(unit) {
  return false;
}

unit PlatformInterface::blkdev_host_input(
  [[maybe_unused]] const_sail_string kind,
  [[maybe_unused]] const_sail_string fields
) {
  return UNIT;
}

unit PlatformInterface::print_string(const_sail_string prefix, const_sail_string msg) {
  (void)prefix;
  (void)msg;
  return UNIT;
}

unit PlatformInterface::print_log(const_sail_string s) {
  (void)s;
  return UNIT;
}

unit PlatformInterface::print_log_instr(const_sail_string s, uint64_t pc) {
  (void)s;
  (void)pc;
  return UNIT;
}

unit PlatformInterface::print_step(unit) {
  return UNIT;
}

bool PlatformInterface::get_config_print_instr(unit) {
  return false;
}

bool PlatformInterface::get_config_print_clint(unit) {
  return false;
}

bool PlatformInterface::get_config_print_exception(unit) {
  return false;
}

bool PlatformInterface::get_config_print_interrupt(unit) {
  return false;
}

bool PlatformInterface::get_config_print_htif(unit) {
  return false;
}

bool PlatformInterface::get_config_print_pma(unit) {
  return false;
}

bool PlatformInterface::get_config_rvfi(unit) {
  return false;
}

bool PlatformInterface::get_config_use_abi_names(unit) {
  return false;
}

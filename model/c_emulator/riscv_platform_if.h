#pragma once

#include "riscv_fast_ops.h"
#include "sail.h"
#include <cstdint>
#include <cstring>
#include <memory>
#include <type_traits>

class callbacks_if;

namespace hart {

class Model;

struct zMemoryAccessTypezIEmem_payloadz5zK;

} // namespace hart

// The Model class derives from this one so when Sail calls C callback
// functions it actually calls methods of this class. However they are
// virtual functions so they actually call the Platform implementations
// (see riscv_model_impl.h). It's done this way because:
//
// a) This allows the platform implementation to access the Model.
// b) This allows exposing the Model in the library without fixing
//    the Platform implementation.

class PlatformInterface {
public:
  virtual bool has_mem_read_callbacks(unit);
  virtual bool has_fetch_mem_read_callbacks(unit);
  virtual bool has_mem_write_callbacks(unit);
  virtual bool has_mem_write_type_callbacks(unit);
  virtual bool has_xreg_write_callbacks(unit);
  virtual bool has_xreg_write_name_callbacks(unit);
  virtual bool has_fast_ram_fetch(unit);
  virtual bool fast_pma_access_ok(uint64_t addr, int64_t width, int64_t kind);
  virtual bool fast_ram_access_ok(uint64_t addr, int64_t width, int64_t kind);
  virtual uint64_t vos_read_ram_u32(uint64_t addr);
  virtual uint64_t vos_read_ram_u64(uint64_t addr, int64_t width);
  virtual unit vos_write_ram_u64(uint64_t addr, int64_t width, uint64_t value);
  virtual bool vos_read_tag_for_paddr(uint64_t paddr);
  virtual unit vos_write_tag_for_paddr(uint64_t paddr, bool tag);

  bool has_decode_cache(unit) const {
    return m_dc_enabled;
  }

  template <typename Inst> void ext_decode_cached(Inst *rop, uint64_t word) {
    static_assert(std::is_trivially_copyable_v<Inst>, "cached instruction must be trivially copyable");
    static_assert(sizeof(Inst) <= kDecodeCacheMaxInstBytes, "cached instruction exceeds slot size");
    if (!m_dc_enabled || !m_decode_cache) {
      decode_instruction_uncached(rop, word);
      return;
    }
    const size_t idx = static_cast<size_t>((word ^ (word >> 12U) ^ (word >> 22U)) & (kDecodeCacheSize - 1U));
    DecodeCacheSlot &slot = m_decode_cache[idx];
    if (slot.key == word) {
      std::memcpy(rop, slot.data, sizeof(Inst));
      return;
    }
    decode_instruction_uncached(rop, word);
    slot.key = word;
    std::memcpy(slot.data, rop, sizeof(Inst));
  }

  virtual unit fetch_callback(sbits opcode);

  virtual unit entropy_draw_callback(bool available, uint64_t value);
  virtual unit entropy_draw_begin_callback(unit);
  virtual uint64_t entropy_draw_value_callback(uint64_t value);

  virtual unit mem_write_callback(const char *type, uint64_t paddr, int64_t width, lbits value, bool tag);

  virtual unit mem_read_callback(const char *type, uint64_t paddr, int64_t width, lbits value, bool tag);

  virtual unit mem_write_u64_callback(const char *type, uint64_t paddr, int64_t width, uint64_t value, bool tag);

  virtual unit mem_read_u64_callback(const char *type, uint64_t paddr, int64_t width, uint64_t value, bool tag);

  virtual unit mem_exception_callback(uint64_t paddr, uint64_t num_of_exception);

  virtual unit xreg_full_write_callback(const_sail_string abi_name, sbits reg, uint64_t value, bool tag);

  virtual unit scr_full_write_callback(const_sail_string name, fbits scr, uint64_t value, bool tag);

  virtual unit csr_full_write_callback(const_sail_string csr_name, unsigned reg, uint64_t value);

  virtual unit csr_full_read_callback(const_sail_string csr_name, unsigned reg, uint64_t value);

  virtual unit vreg_write_callback(unsigned reg, lbits value);

  virtual unit pc_write_callback(uint64_t new_pc);

  virtual unit redirect_callback(uint64_t new_pc);

  virtual unit trap_callback(bool is_interrupt, fbits cause);
  virtual unit xret_callback(bool is_mret);
  virtual unit instret_callback(unit);

  virtual unit plat_term_write(mach_bits);

  // The block device's host persistence boundary (sys/block_device.sail's
  // `blkdev_host_persist`). The default answers that every change is durable:
  // with no bound host image the model's persistent register is the whole
  // medium. The emulator's override writes through to its image
  // (blkdev_image.h).
  virtual bool blkdev_host_persist(uint64_t kind, uint64_t offset, uint64_t length);
  virtual bool blkdev_host_trace_enabled(unit);
  virtual unit blkdev_host_input(const_sail_string kind, const_sail_string fields);

  virtual bool sys_enable_experimental_extensions(unit);

  virtual unit print_string(const_sail_string prefix, const_sail_string msg);
  virtual unit print_log(const_sail_string s);
  virtual unit print_log_instr(const_sail_string s, uint64_t pc);
  virtual unit print_step(unit);

  virtual bool get_config_print_instr(unit);
  virtual bool get_config_print_clint(unit);
  virtual bool get_config_print_exception(unit);
  virtual bool get_config_print_interrupt(unit);
  virtual bool get_config_print_htif(unit);
  virtual bool get_config_print_pma(unit);
  virtual bool get_config_rvfi(unit);
  virtual bool get_config_use_abi_names(unit);

protected:
  static constexpr size_t kDecodeCacheSize = 4096U;
  static constexpr size_t kDecodeCacheMaxInstBytes = 128U;
  struct DecodeCacheSlot {
    uint64_t key = UINT64_MAX;
    alignas(16) unsigned char data[kDecodeCacheMaxInstBytes] = {};
  };

  virtual void decode_instruction_uncached(void *rop, uint64_t word);

  void enable_decode_cache() {
    if (!m_decode_cache) {
      m_decode_cache = std::make_unique<DecodeCacheSlot[]>(kDecodeCacheSize);
    }
    m_dc_enabled = true;
  }

  void invalidate_decode_cache() {
    if (m_decode_cache) {
      for (size_t i = 0; i < kDecodeCacheSize; ++i) {
        m_decode_cache[i].key = UINT64_MAX;
      }
    }
  }

  bool m_dc_enabled = false;
  std::unique_ptr<DecodeCacheSlot[]> m_decode_cache;
};

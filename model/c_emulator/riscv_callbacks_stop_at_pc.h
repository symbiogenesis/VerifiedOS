#pragma once

#include <cstdint>

#include "riscv_callbacks_if.h"
#include "sail.h"

class stop_at_pc_callbacks : public callbacks_if {
public:
  explicit stop_at_pc_callbacks(uint64_t pc) : m_pc(pc) {
  }

  bool stop_requested() const {
    return m_stop_requested;
  }

  bool observes_mem_reads() const override {
    return false;
  }
  bool observes_fetch_mem_reads() const override {
    return false;
  }
  bool observes_mem_writes() const override {
    return false;
  }
  bool observes_mem_write_type() const override {
    return false;
  }
  bool observes_xreg_writes() const override {
    return false;
  }
  bool observes_xreg_write_names() const override {
    return false;
  }

  void pc_write_callback(ModelImpl &, uint64_t new_pc) override {
    if (new_pc == m_pc) {
      m_stop_requested = true;
    }
  }

private:
  uint64_t m_pc = 0;
  bool m_stop_requested = false;
};

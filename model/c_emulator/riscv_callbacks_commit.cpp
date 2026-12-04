#include "riscv_callbacks_commit.h"
#include "riscv_model_impl.h"

#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <gmp.h>
#include <inttypes.h>

namespace {
} // namespace

commit_callbacks::commit_callbacks(FILE *trace_log) : trace_log(trace_log) {
  effects.reserve(512);
  if (trace_log != nullptr) {
    setvbuf(trace_log, nullptr, _IOFBF, 1 << 20);
  }
}

void commit_callbacks::append_formatted(const char *format, ...) {
  va_list args;
  va_start(args, format);
  char buffer[160];
  int len = vsnprintf(buffer, sizeof(buffer), format, args);
  va_end(args);
  if (len > 0) {
    effects.append(buffer, static_cast<size_t>(len) < sizeof(buffer) ? static_cast<size_t>(len) : sizeof(buffer) - 1);
  }
}

// A step's records are buffered and emitted together, so the instruction record
// leads the effects it caused rather than trailing them: an effect belongs to
// the instruction above it, which is what makes the stream a *commit* trace and
// not an event log.
void commit_callbacks::pre_step_callback(ModelImpl &model, bool) {
  pc = model.pc();
  insn = 0;
  effects.clear();
}

void commit_callbacks::post_step_callback(ModelImpl &, bool is_waiting) {
  if (trace_log == nullptr || is_waiting) {
    return;
  }
  char header[96];
  int len = snprintf(header, sizeof(header), "I %" PRIu64 " %016" PRIX64 " %08" PRIX64 "\n", order, pc, insn);
  if (len > 0) {
    fwrite(header, 1, static_cast<size_t>(len), trace_log);
  }
  if (!effects.empty()) {
    fwrite(effects.data(), 1, effects.size(), trace_log);
  }
  effects.clear();
  ++order;
}

void commit_callbacks::fetch_callback(ModelImpl &, sbits opcode) {
  insn = opcode.bits;
}

void commit_callbacks::access(ModelImpl &model, char kind, uint64_t paddr, int64_t width, lbits value, bool tag) {
  const int addr_digits = static_cast<int>((model.physaddrbits_len() + 3) / 4);
  const int val_digits = static_cast<int>((value.len + 3) / 4);
  if (val_digits <= 16 && mpz_sgn(*value.bits) >= 0 && mpz_fits_ulong_p(*value.bits)) {
    const unsigned long v = mpz_get_ui(*value.bits);
    append_formatted(
      "%c %0*" PRIX64 " %" PRId64 " %d %0*lX\n",
      kind,
      addr_digits,
      paddr,
      width,
      tag ? 1 : 0,
      val_digits,
      v
    );
    return;
  }
  char *raw = mpz_get_str(nullptr, -16, *value.bits);
  const size_t raw_len = std::strlen(raw);
  append_formatted(
    "%c %0*" PRIX64 " %" PRId64 " %d ",
    kind,
    addr_digits,
    paddr,
    width,
    tag ? 1 : 0
  );
  if (raw_len < static_cast<size_t>(val_digits)) {
    effects.append(static_cast<size_t>(val_digits) - raw_len, '0');
  }
  effects.append(raw, raw_len);
  effects.push_back('\n');
  void (*release)(void *, size_t) = nullptr;
  mp_get_memory_functions(nullptr, nullptr, &release);
  release(raw, raw_len + 1);
}

void commit_callbacks::mem_write_callback(
  ModelImpl &model,
  const char *,
  uint64_t paddr,
  int64_t width,
  lbits value,
  bool tag
) {
  access(model, 'W', paddr, width, value, tag);
}

void commit_callbacks::mem_read_callback(
  ModelImpl &model,
  const char *type,
  uint64_t paddr,
  int64_t width,
  lbits value,
  bool tag
) {
  // Instruction fetches are dropped rather than reported. They carry nothing
  // the instruction record above them does not, they arrive in 16-bit granules
  // so there are two of them per instruction, and no `rvfi` port reports them,
  // so an executor that fetched differently could not be compared on them
  // anyway.
  if (type != nullptr && std::strcmp(type, "X") == 0) {
    return;
  }
  access(model, 'R', paddr, width, value, tag);
}

void commit_callbacks::xreg_full_write_callback(ModelImpl &, const_sail_string, sbits reg, uint64_t value, bool tag) {
  append_formatted("X %" PRIu64 " %d %016" PRIX64 "\n", reg.bits, tag ? 1 : 0, value);
}

void commit_callbacks::scr_full_write_callback(ModelImpl &, const_sail_string, fbits scr, uint64_t value, bool tag) {
  append_formatted("S %" PRIu64 " %d %016" PRIX64 "\n", scr, tag ? 1 : 0, value);
}

void commit_callbacks::csr_full_write_callback(ModelImpl &, const_sail_string, unsigned reg, uint64_t value) {
  append_formatted("C %03X %016" PRIX64 "\n", reg, value);
}

void commit_callbacks::trap_callback(ModelImpl &, bool is_interrupt, fbits cause) {
  append_formatted("T %d %" PRIu64 "\n", is_interrupt ? 1 : 0, cause);
}

#include "riscv_fast_ops.h"

#include <cassert>
#include <cstdint>
#include <cstdio>

namespace {

bool ref_within_window64(uint64_t addr, int64_t width, uint64_t base, uint64_t size) {
  const __int128 a = static_cast<__int128>(addr);
  const __int128 w = static_cast<__int128>(width);
  const __int128 b = static_cast<__int128>(base);
  const __int128 s = static_cast<__int128>(size);
  return b <= a && (a + w) <= (b + s);
}

bool ref_within_htif_writable(uint64_t addr, int64_t width, uint64_t base) {
  const uint64_t top = base + UINT64_C(8);
  const uint64_t end = addr + static_cast<uint64_t>(width);
  return (addr < top) && (end > base);
}

bool ref_range_subset64(uint64_t a_begin, uint64_t a_size, uint64_t b_begin, uint64_t b_size) {
  const uint64_t a_end = (a_begin + a_size) - b_begin;
  const uint64_t b_end = (b_begin + b_size) - b_begin;
  const uint64_t a_rel = a_begin - b_begin;
  return a_rel <= b_end && a_end <= b_end && a_rel <= a_end;
}

void ref_cap_bounds(
    uint64_t E_raw, uint64_t B_raw, uint64_t T_raw, uint64_t addr_raw,
    uint64_t &base_out, uint64_t &top_out) {
  const uint64_t mask36 = (UINT64_C(1) << 36) - 1U;
  const uint64_t mask37 = (UINT64_C(1) << 37) - 1U;
  const uint64_t E_val = E_raw & UINT64_C(0x1F);
  const unsigned E = E_val < 30U ? static_cast<unsigned>(E_val) : 30U;
  const uint64_t a = addr_raw & mask36;
  const uint64_t B = B_raw & UINT64_C(0xFF);
  const uint64_t T = T_raw & UINT64_C(0xFF);

  const uint64_t a3 = (a >> (E + 5U)) & UINT64_C(7);
  const uint64_t B3 = (B >> 5U) & UINT64_C(7);
  const uint64_t T3 = (T >> 5U) & UINT64_C(7);
  const uint64_t R3 = (B3 - 1U) & UINT64_C(7);

  const int aHi = (a3 < R3) ? 1 : 0;
  const int bHi = (B3 < R3) ? 1 : 0;
  const int tHi = (T3 < R3) ? 1 : 0;

  const __int128 a_top = static_cast<__int128>(a >> (E + 8U));
  const __int128 base_top = (a_top + (bHi - aHi)) & static_cast<__int128>(mask36);
  const __int128 top_top = (a_top + (tHi - aHi)) & static_cast<__int128>(mask36);

  const __int128 base_full = (base_top << (E + 8U)) | (static_cast<__int128>(B) << E);
  const __int128 top_full = (top_top << (E + 8U)) | (static_cast<__int128>(T) << E);

  const uint64_t base37 = static_cast<uint64_t>(base_full) & mask37;
  uint64_t top37 = static_cast<uint64_t>(top_full) & mask37;

  const unsigned base2 = static_cast<unsigned>((base37 >> 35U) & UINT64_C(1));
  const unsigned top2 = static_cast<unsigned>((top37 >> 35U) & UINT64_C(3));
  if (E < 29U && ((top2 - base2) & 3U) > 1U) {
    top37 ^= (UINT64_C(1) << 36);
  }
  base_out = base37 & mask36;
  top_out = top37;
}

bool ref_in_cap_bounds(
    uint64_t E_raw, uint64_t B_raw, uint64_t T_raw, uint64_t cap_addr, uint64_t addr, int64_t size) {
  uint64_t base = 0;
  uint64_t top = 0;
  ref_cap_bounds(E_raw, B_raw, T_raw, cap_addr, base, top);
  const __int128 a = static_cast<__int128>(addr);
  const __int128 s = static_cast<__int128>(size);
  return a >= static_cast<__int128>(base) && (a + s) <= static_cast<__int128>(top);
}

void test_windows() {
  const uint64_t addrs[] = {
      0, 1, 7, 8, 0x1000, 0x7FFFFFFFFFFFFFFFULL, 0x8000000000000000ULL,
      0xFFFFFFFFFFFFFFF0ULL, 0xFFFFFFFFFFFFFFF8ULL, 0xFFFFFFFFFFFFFFFFULL};
  const int64_t widths[] = {1, 2, 4, 8, 16, 4096};
  const uint64_t bases[] = {
      0, 8, 0x1000, 0x8000000000000000ULL, 0xFFFFFFFFFFFFFFF8ULL, 0xFFFFFFFFFFFFFFFFULL};
  const uint64_t sizes[] = {
      0, 1, 7, 8, 16, 0x1000, 0xFFFFFFFFFFFFFFFFULL};

  for (uint64_t a : addrs) {
    for (int64_t w : widths) {
      for (uint64_t b : bases) {
        assert(vos_within_htif_writable(a, w, b) == ref_within_htif_writable(a, w, b));
        for (uint64_t s : sizes) {
          assert(vos_within_window64(a, w, b, s) == ref_within_window64(a, w, b, s));
          assert(vos_range_subset64(a, static_cast<uint64_t>(w), b, s) ==
                 ref_range_subset64(a, static_cast<uint64_t>(w), b, s));
        }
      }
    }
  }
  assert(vos_bits64_of_width(4096) == 4096);
  assert(vos_lteq_u64(0xFFFFFFFFFFFFFFFFULL, 0xFFFFFFFFFFFFFFFFULL));
  assert(!vos_lteq_u64(0xFFFFFFFFFFFFFFFFULL, 0));
  assert(vos_ltu_u64(0, 0xFFFFFFFFFFFFFFFFULL));
  assert(!vos_ltu_u64(0x8000000000000000ULL, 0x8000000000000000ULL));
}

void test_cap_bounds() {
  const uint64_t mantissas[] = {0x00, 0x01, 0x1F, 0x20, 0x40, 0x7F, 0x80, 0xE0, 0xFF};
  const uint64_t addrs[] = {
      0ULL, 0x100ULL, (UINT64_C(1) << 35) - 1U, UINT64_C(1) << 35,
      (UINT64_C(1) << 36) - 1U, UINT64_C(0xF80000000)};
  const uint64_t test_addrs[] = {
      0ULL, 0x100ULL, (UINT64_C(1) << 36) - 8U, UINT64_C(1) << 36, UINT64_C(0xFFFFFFFFFFFFFFFF)};
  const int64_t sizes[] = {0, 1, 8, 16, static_cast<int64_t>(UINT64_C(1) << 36)};

  for (uint64_t e = 0; e <= 31; ++e) {
    for (uint64_t b : mantissas) {
      for (uint64_t t : mantissas) {
        for (uint64_t ca : addrs) {
          uint64_t ref_b = 0;
          uint64_t ref_t = 0;
          ref_cap_bounds(e, b, t, ca, ref_b, ref_t);
          assert(vos_cap_bounds_base(e, b, t, ca) == ref_b);
          assert(vos_cap_bounds_top(e, b, t, ca) == ref_t);
          for (uint64_t ta : test_addrs) {
            for (int64_t sz : sizes) {
              assert(vos_in_cap_bounds(e, b, t, ca, ta, sz) ==
                     ref_in_cap_bounds(e, b, t, ca, ta, sz));
            }
          }
        }
      }
    }
  }
}

} // namespace

int main() {
  test_windows();
  test_cap_bounds();
  std::puts("fast_ops: OK");
  return 0;
}

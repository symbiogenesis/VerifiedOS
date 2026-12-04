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
  uint64_t E_raw,
  uint64_t B_raw,
  uint64_t T_raw,
  uint64_t addr_raw,
  uint64_t &base_out,
  uint64_t &top_out
) {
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

bool ref_in_cap_bounds(uint64_t E_raw, uint64_t B_raw, uint64_t T_raw, uint64_t cap_addr, uint64_t addr, int64_t size) {
  uint64_t base = 0;
  uint64_t top = 0;
  ref_cap_bounds(E_raw, B_raw, T_raw, cap_addr, base, top);
  const __int128 a = static_cast<__int128>(addr);
  const __int128 s = static_cast<__int128>(size);
  return a >= static_cast<__int128>(base) && (a + s) <= static_cast<__int128>(top);
}

void test_windows() {
  const uint64_t addrs[] = {
    0,
    1,
    7,
    8,
    0x1000,
    0x7FFFFFFFFFFFFFFFULL,
    0x8000000000000000ULL,
    0xFFFFFFFFFFFFFFF0ULL,
    0xFFFFFFFFFFFFFFF8ULL,
    0xFFFFFFFFFFFFFFFFULL
  };
  const int64_t widths[] = {1, 2, 4, 8, 16, 4096};
  const uint64_t bases[] = {0, 8, 0x1000, 0x8000000000000000ULL, 0xFFFFFFFFFFFFFFF8ULL, 0xFFFFFFFFFFFFFFFFULL};
  const uint64_t sizes[] = {0, 1, 7, 8, 16, 0x1000, 0xFFFFFFFFFFFFFFFFULL};

  for (uint64_t a : addrs) {
    for (int64_t w : widths) {
      for (uint64_t b : bases) {
        assert(vos_within_htif_writable(a, w, b) == ref_within_htif_writable(a, w, b));
        for (uint64_t s : sizes) {
          assert(vos_within_window64(a, w, b, s) == ref_within_window64(a, w, b, s));
          assert(
            vos_range_subset64(a, static_cast<uint64_t>(w), b, s) ==
            ref_range_subset64(a, static_cast<uint64_t>(w), b, s)
          );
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
  const uint64_t addrs[] =
    {0ULL, 0x100ULL, (UINT64_C(1) << 35) - 1U, UINT64_C(1) << 35, (UINT64_C(1) << 36) - 1U, UINT64_C(0xF80000000)};
  const uint64_t test_addrs[] =
    {0ULL, 0x100ULL, (UINT64_C(1) << 36) - 8U, UINT64_C(1) << 36, UINT64_C(0xFFFFFFFFFFFFFFFF)};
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
              assert(vos_in_cap_bounds(e, b, t, ca, ta, sz) == ref_in_cap_bounds(e, b, t, ca, ta, sz));
            }
          }
        }
      }
    }
  }
}

bool ref_fast_rep_check(uint64_t E_raw, uint64_t B_raw, uint64_t addr_raw, uint64_t inc_raw) {
  const unsigned E = static_cast<unsigned>(E_raw & UINT64_C(0x1F));
  if (E >= 28U) {
    return true;
  }
  const uint64_t mask36 = (UINT64_C(1) << 36) - 1U;
  const uint64_t i36 = inc_raw & mask36;
  const bool sign = (i36 >> 35U) != 0;
  const int64_t i_signed = sign ? static_cast<int64_t>(i36 | ~mask36) : static_cast<int64_t>(i36);
  const int64_t i_top = i_signed >> (E + 8U);
  const uint64_t i_mid = (i36 >> E) & UINT64_C(0xFF);
  const uint64_t a_mid = ((addr_raw & mask36) >> E) & UINT64_C(0xFF);
  const uint64_t B3 = (B_raw >> 5U) & UINT64_C(7);
  const uint64_t R3 = (B3 - 1U) & UINT64_C(7);
  const uint64_t R = R3 << 5U;
  const uint64_t diff = (R - a_mid) & UINT64_C(0xFF);
  const uint64_t diff1 = (diff - 1U) & UINT64_C(0xFF);
  if (i_top == 0) {
    return i_mid < diff1;
  }
  if (i_top == -1) {
    return (i_mid >= diff) && (R != a_mid);
  }
  return false;
}

bool ref_ranges_overlap64(uint64_t addr, int64_t width, uint64_t base, uint64_t size) {
  if (width <= 0) {
    return false;
  }
  const unsigned __int128 a = addr;
  const unsigned __int128 w = static_cast<uint64_t>(width);
  const unsigned __int128 b = base;
  const unsigned __int128 s = size;
  return a < (b + s) && b < (a + w);
}

void test_align_reg_and_rep() {
  const uint64_t ov_addrs[] =
    {0, 1, 7, 8, 0x1000, 0x7FFFFFFFFFFFFFFFULL, 0x8000000000000000ULL, 0xFFFFFFFFFFFFFFF8ULL, 0xFFFFFFFFFFFFFFFFULL};
  const int64_t ov_widths[] = {0, 1, 4, 8, 4096};
  const uint64_t ov_bases[] = {0, 8, 0x1000, 0x8000000000000000ULL, 0xFFFFFFFFFFFFFFF8ULL, 0xFFFFFFFFFFFFFFFFULL};
  const uint64_t ov_sizes[] = {0, 1, 8, 0x1000, 0xFFFFFFFFFFFFFFFFULL};
  for (uint64_t a : ov_addrs) {
    for (int64_t w : ov_widths) {
      for (uint64_t b : ov_bases) {
        for (uint64_t s : ov_sizes) {
          assert(vos_ranges_overlap64(a, w, b, s) == ref_ranges_overlap64(a, w, b, s));
        }
      }
    }
  }
  for (int64_t r = 0; r <= 31; ++r) {
    assert(vos_bits5_of_regno(r) == static_cast<uint64_t>(r));
  }
  const int64_t widths[] = {1, 2, 3, 4, 8, 16, 32, 64, 4096};
  const uint64_t addrs[] = {0, 1, 2, 3, 4, 7, 8, 15, 16, 63, 64, 4095, 4096, UINT64_MAX};
  for (int64_t w : widths) {
    for (uint64_t a : addrs) {
      assert(vos_is_aligned64(a, w) == ((a % static_cast<uint64_t>(w)) == 0));
    }
  }
  const uint64_t bs[] = {0x00, 0x1F, 0x20, 0x21, 0x80, 0xE0, 0xFF};
  const uint64_t cas[] =
    {0ULL, 1ULL, 0xFFULL, 0x100ULL, (UINT64_C(1) << 35) - 1U, UINT64_C(1) << 35, (UINT64_C(1) << 36) - 1U};
  const uint64_t incs[] = {
    0ULL,
    1ULL,
    0xFEULL,
    0xFFULL,
    0x100ULL,
    0x1000ULL,
    (UINT64_C(1) << 35) - 1U,
    UINT64_C(1) << 35,
    ((UINT64_C(1) << 36) - 1U) & ~UINT64_C(0xFF),
    (UINT64_C(1) << 36) - 2U,
    (UINT64_C(1) << 36) - 1U
  };
  for (uint64_t e = 0; e <= 31; ++e) {
    for (uint64_t b : bs) {
      for (uint64_t ca : cas) {
        for (uint64_t inc : incs) {
          assert(vos_fast_rep_check(e, b, ca, inc) == ref_fast_rep_check(e, b, ca, inc));
        }
      }
    }
  }
}

void test_safe_ram_and_u64_ops() {
  const uint64_t values[] = {
    UINT64_C(0),
    UINT64_C(0x7F),
    UINT64_C(0x80),
    UINT64_C(0x8001),
    UINT64_C(0x80000001),
    UINT64_C(0x0123456789ABCDEF),
    UINT64_MAX
  };
  for (uint64_t v : values) {
    assert(vos_mask_u64(v, 1) == (v & UINT64_C(0xFF)));
    assert(vos_mask_u64(v, 2) == (v & UINT64_C(0xFFFF)));
    assert(vos_mask_u64(v, 4) == (v & UINT64_C(0xFFFFFFFF)));
    assert(vos_mask_u64(v, 8) == v);

    assert(vos_extend_loaded_u64(v, 1, true) == (v & UINT64_C(0xFF)));
    assert(vos_extend_loaded_u64(v, 1, false) == static_cast<uint64_t>(static_cast<int64_t>(static_cast<int8_t>(v))));
    assert(vos_extend_loaded_u64(v, 2, true) == (v & UINT64_C(0xFFFF)));
    assert(vos_extend_loaded_u64(v, 2, false) == static_cast<uint64_t>(static_cast<int64_t>(static_cast<int16_t>(v))));
    assert(vos_extend_loaded_u64(v, 4, true) == (v & UINT64_C(0xFFFFFFFF)));
    assert(vos_extend_loaded_u64(v, 4, false) == static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v))));
    assert(vos_extend_loaded_u64(v, 8, true) == v);
    assert(vos_extend_loaded_u64(v, 8, false) == v);
  }

  std::vector<SafeRamRegion> regions;
  vos_append_pma_ram_region(regions, UINT64_C(0x80000000), UINT64_C(0x10000000), true, true, true);
  // Empty and non-overlapping subtractions keep region intact.
  vos_subtract_ram_window(regions, UINT64_C(0x80001000), 0);
  vos_subtract_ram_window(regions, UINT64_C(0x10000000), UINT64_C(0x1000));
  vos_subtract_ram_window(regions, UINT64_C(0x90000000), UINT64_C(0x1000));
  assert(regions.size() == 1);
  // Interior hole splits into left and right.
  vos_subtract_ram_window(regions, UINT64_C(0x80100000), UINT64_C(0x1000));
  assert(regions.size() == 2);
  assert(vos_safe_ram_ok(regions, UINT64_C(0x800FFFF8), 8, 1));
  assert(!vos_safe_ram_ok(regions, UINT64_C(0x80100000), 8, 1));
  assert(!vos_safe_ram_ok(regions, UINT64_C(0x800FFFFC), 8, 1)); // misaligned
  assert(vos_safe_ram_ok(regions, UINT64_C(0x80101000), 8, 2));
  // Overlap across boundary trims adjacent side; adjacent subtraction leaves zero-gap intact.
  vos_subtract_ram_window(regions, UINT64_C(0x80000000), UINT64_C(0x1000));
  assert(vos_safe_ram_ok(regions, UINT64_C(0x80001000), 4, 0));
  assert(!vos_safe_ram_ok(regions, UINT64_C(0x80000FFC), 4, 0));

  // Highest 64-bit address range (overflow-free end).
  std::vector<SafeRamRegion> high;
  vos_append_pma_ram_region(high, UINT64_C(0xFFFFFFFFFFFFFFF0), UINT64_C(16), true, true, true);
  assert(vos_safe_ram_ok(high, UINT64_C(0xFFFFFFFFFFFFFFF8), 8, 2));
  vos_subtract_ram_window(high, UINT64_C(0xFFFFFFFFFFFFFFF8), UINT64_C(8));
  assert(!vos_safe_ram_ok(high, UINT64_C(0xFFFFFFFFFFFFFFF8), 8, 2));
  assert(vos_safe_ram_ok(high, UINT64_C(0xFFFFFFFFFFFFFFF0), 8, 2));
}

} // namespace

int main() {
  test_windows();
  test_cap_bounds();
  test_align_reg_and_rep();
  test_safe_ram_and_u64_ops();
  std::puts("fast_ops: OK");
  return 0;
}

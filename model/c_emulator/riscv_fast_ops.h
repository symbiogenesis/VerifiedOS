#pragma once

#include <cstdint>

inline bool vos_within_window64(uint64_t addr, int64_t width, uint64_t base, uint64_t size) {
  if (width <= 0) {
    return addr >= base;
  }
  const uint64_t w = static_cast<uint64_t>(width);
  return addr >= base && w <= size && (addr - base) <= (size - w);
}

inline bool vos_within_htif_writable(uint64_t addr, int64_t width, uint64_t base) {
  return (addr < static_cast<uint64_t>(base + UINT64_C(8))) &&
         (static_cast<uint64_t>(addr + static_cast<uint64_t>(width)) > base);
}

inline bool vos_range_subset64(uint64_t a_begin, uint64_t a_size, uint64_t b_begin, uint64_t b_size) {
  const uint64_t rel_begin = a_begin - b_begin;
  const uint64_t rel_end = static_cast<uint64_t>(a_begin + a_size) - b_begin;
  return rel_begin <= b_size && rel_end <= b_size && rel_begin <= rel_end;
}

inline uint64_t vos_bits64_of_width(int64_t width) {
  return static_cast<uint64_t>(width);
}

inline bool vos_lteq_u64(uint64_t a, uint64_t b) {
  return a <= b;
}

inline bool vos_ltu_u64(uint64_t a, uint64_t b) {
  return a < b;
}

inline void vos_cap_bounds_parts(
  uint64_t E_raw,
  uint64_t B_raw,
  uint64_t T_raw,
  uint64_t addr_raw,
  uint64_t &base36_out,
  uint64_t &top37_out
) {
  constexpr uint64_t kAddrMask = (UINT64_C(1) << 36) - 1U;
  constexpr uint64_t kLenMask = (UINT64_C(1) << 37) - 1U;
  constexpr unsigned kMantissaWidth = 8U;
  constexpr unsigned kMaxE = 30U;

  const uint64_t E_u = E_raw & UINT64_C(0x1F);
  const unsigned E = E_u > kMaxE ? kMaxE : static_cast<unsigned>(E_u);
  const uint64_t a = addr_raw & kAddrMask;
  const uint64_t B = B_raw & UINT64_C(0xFF);
  const uint64_t T = T_raw & UINT64_C(0xFF);

  const unsigned a3 = static_cast<unsigned>((a >> (E + kMantissaWidth - 3U)) & UINT64_C(7));
  const unsigned B3 = static_cast<unsigned>((B >> 5) & UINT64_C(7));
  const unsigned T3 = static_cast<unsigned>((T >> 5) & UINT64_C(7));
  const unsigned R3 = (B3 - 1U) & 7U;

  const int64_t aHi = (a3 < R3) ? 1 : 0;
  const int64_t bHi = (B3 < R3) ? 1 : 0;
  const int64_t tHi = (T3 < R3) ? 1 : 0;

  const int64_t correction_base = bHi - aHi;
  const int64_t correction_top = tHi - aHi;

  const uint64_t a_top = a >> (E + kMantissaWidth);
  const uint64_t a_top_base = static_cast<uint64_t>(static_cast<int64_t>(a_top) + correction_base);
  const uint64_t a_top_top = static_cast<uint64_t>(static_cast<int64_t>(a_top) + correction_top);

  const uint64_t base37 = ((a_top_base << (E + kMantissaWidth)) | (B << E)) & kLenMask;
  uint64_t top37 = ((a_top_top << (E + kMantissaWidth)) | (T << E)) & kLenMask;

  const unsigned base2 = static_cast<unsigned>((base37 >> 35) & UINT64_C(1));
  const unsigned top2 = static_cast<unsigned>((top37 >> 35) & UINT64_C(3));
  if (E < (kMaxE - 1U) && ((top2 - base2) & 3U) > 1U) {
    top37 ^= (UINT64_C(1) << 36);
  }

  base36_out = base37 & kAddrMask;
  top37_out = top37;
}

inline uint64_t vos_cap_bounds_base(uint64_t E_raw, uint64_t B_raw, uint64_t T_raw, uint64_t addr_raw) {
  uint64_t base36 = 0;
  uint64_t top37 = 0;
  vos_cap_bounds_parts(E_raw, B_raw, T_raw, addr_raw, base36, top37);
  return base36;
}

inline uint64_t vos_cap_bounds_top(uint64_t E_raw, uint64_t B_raw, uint64_t T_raw, uint64_t addr_raw) {
  uint64_t base36 = 0;
  uint64_t top37 = 0;
  vos_cap_bounds_parts(E_raw, B_raw, T_raw, addr_raw, base36, top37);
  return top37;
}

inline bool vos_in_cap_bounds(
  uint64_t E_raw,
  uint64_t B_raw,
  uint64_t T_raw,
  uint64_t cap_addr,
  uint64_t addr,
  int64_t size
) {
  uint64_t base36 = 0;
  uint64_t top37 = 0;
  vos_cap_bounds_parts(E_raw, B_raw, T_raw, cap_addr, base36, top37);
  if (size < 0) {
    return addr >= base36 && static_cast<__int128>(addr) + static_cast<__int128>(size) <= static_cast<__int128>(top37);
  }
  return addr >= base36 && addr <= top37 && static_cast<uint64_t>(size) <= (top37 - addr);
}

inline uint64_t vos_bits5_of_regno(int64_t r) {
  return static_cast<uint64_t>(r) & UINT64_C(0x1F);
}

inline bool vos_is_aligned64(uint64_t addr, int64_t width) {
  if (width <= 0) {
    return false;
  }
  const uint64_t w = static_cast<uint64_t>(width);
  if ((w & (w - UINT64_C(1))) == 0) {
    return (addr & (w - UINT64_C(1))) == 0;
  }
  return (addr % w) == 0;
}

inline bool vos_ranges_overlap64(uint64_t addr, int64_t width, uint64_t base, uint64_t size) {
  if (width <= 0) {
    return false;
  }
  const unsigned __int128 a = addr;
  const unsigned __int128 w = static_cast<uint64_t>(width);
  const unsigned __int128 b = base;
  const unsigned __int128 s = size;
  return a < (b + s) && b < (a + w);
}

inline bool vos_fast_rep_check(uint64_t E_raw, uint64_t B_raw, uint64_t addr_raw, uint64_t inc_raw) {
  const unsigned E = static_cast<unsigned>(E_raw & UINT64_C(0x1F));
  if (E >= 28U) {
    return true;
  }
  constexpr uint64_t kAddrMask = (UINT64_C(1) << 36) - 1U;
  const uint64_t i36 = inc_raw & kAddrMask;
  const unsigned top_shift = E + 8U;
  const uint64_t top_bits = i36 >> top_shift;
  const uint64_t top_mask = (UINT64_C(1) << (36U - top_shift)) - 1U;
  const unsigned i_mid = static_cast<unsigned>((i36 >> E) & UINT64_C(0xFF));
  const unsigned a_mid = static_cast<unsigned>(((addr_raw & kAddrMask) >> E) & UINT64_C(0xFF));
  const unsigned R = static_cast<unsigned>((((B_raw >> 5U) - UINT64_C(1)) & UINT64_C(7)) << 5U);
  const unsigned diff = (R - a_mid) & 0xFFU;
  const unsigned diff1 = (diff - 1U) & 0xFFU;
  if (top_bits == 0) {
    return i_mid < diff1;
  }
  if (top_bits == top_mask) {
    return (i_mid >= diff) && (R != a_mid);
  }
  return false;
}

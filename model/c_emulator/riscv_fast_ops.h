#pragma once

#include <cstdint>
#include <vector>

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

inline uint64_t vos_mask_u64(uint64_t value, int64_t width) {
  if (width >= 8) {
    return value;
  }
  if (width <= 0) {
    return 0;
  }
  return value & ((UINT64_C(1) << (static_cast<unsigned>(width) * 8U)) - UINT64_C(1));
}

inline uint64_t vos_extend_loaded_u64(uint64_t raw, int64_t width, bool is_unsigned) {
  if (width <= 0) {
    return 0;
  }
  if (width >= 8) {
    return raw;
  }
  const unsigned bits = static_cast<unsigned>(width) * 8U;
  const uint64_t mask = (UINT64_C(1) << bits) - UINT64_C(1);
  const uint64_t masked = raw & mask;
  if (is_unsigned) {
    return masked;
  }
  const uint64_t sign_bit = UINT64_C(1) << (bits - 1U);
  return (masked ^ sign_bit) - sign_bit;
}

struct SafeRamRegion {
  uint64_t begin;
  uint64_t last;
  bool executable;
  bool readable;
  bool writable;
};

inline void vos_append_pma_ram_region(
  std::vector<SafeRamRegion> &regions,
  uint64_t base,
  uint64_t size,
  bool executable,
  bool readable,
  bool writable
) {
  if (size == 0) {
    return;
  }
  constexpr unsigned __int128 kLimit = static_cast<unsigned __int128>(1) << 64U;
  const unsigned __int128 begin = base;
  const unsigned __int128 raw_end = begin + size;
  const unsigned __int128 end = raw_end > kLimit ? kLimit : raw_end;
  if (end <= begin) {
    return;
  }
  regions.push_back({base, static_cast<uint64_t>(end - 1U), executable, readable, writable});
}

inline void vos_subtract_ram_window(std::vector<SafeRamRegion> &regions, uint64_t base, uint64_t size) {
  if (size == 0 || regions.empty()) {
    return;
  }
  constexpr unsigned __int128 kLimit = static_cast<unsigned __int128>(1) << 64U;
  const unsigned __int128 w_begin = base;
  const unsigned __int128 raw_w_end = w_begin + size;
  const unsigned __int128 w_end = raw_w_end > kLimit ? kLimit : raw_w_end;
  if (w_end <= w_begin) {
    return;
  }
  std::vector<SafeRamRegion> next;
  next.reserve(regions.size() + 1U);
  for (const auto &r : regions) {
    const unsigned __int128 r_begin = r.begin;
    const unsigned __int128 r_end = static_cast<unsigned __int128>(r.last) + 1U;
    if (w_end <= r_begin || w_begin >= r_end) {
      next.push_back(r);
      continue;
    }
    if (w_begin > r_begin) {
      next.push_back({r.begin, static_cast<uint64_t>(w_begin - 1U), r.executable, r.readable, r.writable});
    }
    if (w_end < r_end) {
      next.push_back({static_cast<uint64_t>(w_end), r.last, r.executable, r.readable, r.writable});
    }
  }
  regions.swap(next);
}

inline bool vos_safe_ram_ok(const std::vector<SafeRamRegion> &regions, uint64_t addr, int64_t width, int64_t kind) {
  if (width <= 0 || !vos_is_aligned64(addr, width)) {
    return false;
  }
  const uint64_t w_m1 = static_cast<uint64_t>(width) - UINT64_C(1);
  const uint64_t last = addr + w_m1;
  if (last < addr) {
    return false;
  }
  for (const auto &r : regions) {
    if (addr >= r.begin && last <= r.last) {
      if (kind == 0) {
        return r.executable;
      }
      if (kind == 1) {
        return r.readable;
      }
      if (kind == 2) {
        return r.writable;
      }
      return false;
    }
  }
  return false;
}

// SPDX-License-Identifier: Apache-2.0
//
// The frozen 64+1-bit capability format and algebra. Sail governs the format
// and its behavior. [cap_format.sail](../model/model/core/cap_format.sail)
// [cap_common.sail](../model/model/core/cap_common.sail)
//
// The imported CHERI-CVA6 package implements the 128-bit ISAv8/v9 lineage.
// [Format delta](../docs/hardware/rtl-reparameterization-delta.md#21-the-format-package)
//
// K-79 checks widths and packing against Sail. The lint-clean package runs
// in a testbench that replays Sail's exact function outputs.
// [RTL cross-check](../tools/vos/cli/rtl.py#cmd_crosscheck)
// R2 separately compares capability-aware commit traces. Refinement is open.
//
// R1 owns instruction decode, the datapath and the register file. The ISA
// excludes CRAM, CRRL and CSetBoundsExact (R-15-007k, R-08-011), including
// their representable-alignment mask.

package vos_cheri_pkg;

  // 1. Field widths. K-79 checks the six packed fields against cap_format.sail,
  // the expanded bitmap and reserved type count against cap_common.sail, and
  // XLEN against xlen.sail. The fields use all 64 bits, leaving none for
  // reserved bits, software permissions, mode or revocation colour.

  // One validity tag per capability-sized 64-bit granule.
  localparam int unsigned CapSize = 8;
  localparam int unsigned Log2CapSize = 3;
  localparam int unsigned CapWidth = 8 * CapSize;

  // Shared granule group for the four block operations, including allocation
  // by cbo.zero and tag reporting by cloadtags.
  localparam int unsigned Log2CapBlockSize = 6;
  localparam int unsigned CapsPerBlock = 2 ** (Log2CapBlockSize - Log2CapSize);

  // Index into the 32 permission sets (section 4).
  localparam int unsigned CapPermsCodeWidth = 5;
  localparam int unsigned CapPermsWidth = 12;

  // Composition allocates thirteen of sixteen object types. The architecture
  // reserves the unsealed codepoint and both sentry edges.
  localparam int unsigned CapOTypeWidth = 4;
  localparam int unsigned ReservedOTypes = 3;

  // The encoding derives the top mantissa's high two bits.
  localparam int unsigned CapMantissaWidth = 8;
  localparam int unsigned CapEWidth = 5;
  localparam int unsigned CapStoredTWidth = CapMantissaWidth - 2;

  // A 36-bit address field bounds the physical space. XLEN-wide effective
  // addresses reach memory only after capability checks.
  localparam int unsigned CapAddrWidth = 36;
  localparam int unsigned CapLenWidth = CapAddrWidth + 1;
  localparam int unsigned Xlen = 64;

  // The maximum effective exponent sets the reset top to 2^CapAddrWidth.
  localparam int unsigned CapMaxE = CapLenWidth - CapMantissaWidth + 1;

  typedef logic [CapWidth-1:0]         cap_bits_t;
  typedef logic [CapAddrWidth-1:0]     cap_addr_t;
  typedef logic [CapLenWidth-1:0]      cap_len_t;
  typedef logic [CapOTypeWidth-1:0]    cap_otype_t;
  typedef logic [CapPermsCodeWidth-1:0] cap_perms_code_t;
  typedef logic [CapPermsWidth-1:0]    cap_perms_t;
  typedef logic [CapMantissaWidth-1:0] cap_mant_t;
  typedef logic [CapStoredTWidth-1:0]  cap_stored_t_t;
  typedef logic [CapEWidth-1:0]        cap_e_t;

  // 2. Packed and decoded forms

  // Low address bits give integer and capability views the same address in
  // the merged register file.
  typedef struct packed {
    cap_perms_code_t perms;
    cap_otype_t      otype;
    cap_e_t          e_field;
    cap_mant_t       b;
    cap_stored_t_t   t;
    cap_addr_t       address;
  } enc_capability_t;

  // e is the effective exponent, normalized is its case flag, and t includes
  // the derived high bits.
  typedef struct packed {
    logic            tag;
    cap_perms_code_t perms;
    logic            normalized;
    cap_e_t          e;
    cap_mant_t       b;
    cap_mant_t       t;
    cap_otype_t      otype;
    cap_addr_t       address;
  } capability_t;

  // 3. Sealing. For coarse-grained CFI, cjalr accepts forward-edge sentries
  // at calls and backward-edge sentries at returns.

  localparam cap_otype_t OTypeUnsealed  = 4'b1111;
  localparam cap_otype_t OTypeSentryFwd = 4'b1110;
  localparam cap_otype_t OTypeSentryBwd = 4'b1101;
  localparam int unsigned CapMaxOType = (2 ** CapOTypeWidth) - 1 - ReservedOTypes;

  function automatic logic is_cap_sealed(capability_t cap);
    return cap.otype != OTypeUnsealed;
  endfunction

  // Reserved types include both sentries and the all-ones unsealed codepoint.
  function automatic logic has_reserved_otype(capability_t cap);
    return {1'b0, cap.otype} > (CapOTypeWidth + 1)'(CapMaxOType);
  endfunction

  function automatic logic is_sentry(capability_t cap);
    return (cap.otype == OTypeSentryFwd) || (cap.otype == OTypeSentryBwd);
  endfunction

  function automatic capability_t seal_cap(capability_t cap, cap_otype_t otyp);
    capability_t ret = cap;
    ret.otype = otyp;
    return ret;
  endfunction

  function automatic capability_t unseal_cap(capability_t cap);
    capability_t ret = cap;
    ret.otype = OTypeUnsealed;
    return ret;
  endfunction

  // 4. Permissions. Every codepoint decodes to a frozen set. This total
  // enumeration supplies the legality invariant. No set combines seal
  // with unseal or store with execute.

  // Bit positions in the expanded bitmap, least significant first:
  //
  //   0 global                 4 store-capability       8  permit-execute
  //   1 permit-load            5 store-local-capability 9  permit-seal
  //   2 permit-store           6 load-global            10 permit-unseal
  //   3 load-capability        7 load-mutable           11 access-system-registers
  localparam int unsigned PermGlobal    = 0;
  localparam int unsigned PermLoad      = 1;
  localparam int unsigned PermStore     = 2;
  localparam int unsigned PermLoadCap   = 3;
  localparam int unsigned PermStoreCap  = 4;
  localparam int unsigned PermStoreLocal = 5;
  localparam int unsigned PermLoadGlobal = 6;
  localparam int unsigned PermLoadMutable = 7;
  localparam int unsigned PermExecute   = 8;
  localparam int unsigned PermSeal      = 9;
  localparam int unsigned PermUnseal    = 10;
  localparam int unsigned PermAsr       = 11;

  // Bit 4 gives each of sixteen authority shapes local and global forms.
  // Global controls where the capability can be stored.
  localparam cap_perms_code_t PermsNone        = 5'b00000; // the bottom element
  localparam cap_perms_code_t PermsR           = 5'b00001;
  localparam cap_perms_code_t PermsRW          = 5'b00010;
  localparam cap_perms_code_t PermsRCap        = 5'b00011;
  localparam cap_perms_code_t PermsRCapLg      = 5'b00100;
  localparam cap_perms_code_t PermsRCapLmLg    = 5'b00101;
  localparam cap_perms_code_t PermsRwCap       = 5'b00110;
  localparam cap_perms_code_t PermsRwCapLg     = 5'b00111;
  localparam cap_perms_code_t PermsDataRoot    = 5'b01000;
  localparam cap_perms_code_t PermsStack       = 5'b01001;
  localparam cap_perms_code_t PermsX           = 5'b01010;
  localparam cap_perms_code_t PermsXCapLg      = 5'b01011;
  localparam cap_perms_code_t PermsCodeRoot    = 5'b01100;
  localparam cap_perms_code_t PermsCodeRootAsr = 5'b01101;
  localparam cap_perms_code_t PermsSeal        = 5'b01110;
  localparam cap_perms_code_t PermsUnseal      = 5'b01111;
  localparam cap_perms_code_t PermsGlobalBit   = 5'b10000;

  // Bits 11 to 1 encode ASR US SE X LM LG SL SC LC W R, above global at bit 0.
  function automatic cap_perms_t perms_expand(cap_perms_code_t code);
    logic [10:0] shape;
    unique case (code[3:0])
      4'b0000: shape = 11'b000_0000_0000; // {}
      4'b0001: shape = 11'b000_0000_0001; // {R}
      4'b0010: shape = 11'b000_0000_0011; // {R,W}
      4'b0011: shape = 11'b000_0000_0101; // {R,LC}
      4'b0100: shape = 11'b000_0010_0101; // {R,LC,LG}
      4'b0101: shape = 11'b000_0110_0101; // {R,LC,LM,LG}
      4'b0110: shape = 11'b000_0000_1111; // {R,W,LC,SC}
      4'b0111: shape = 11'b000_0010_1111; // {R,W,LC,SC,LG}
      4'b1000: shape = 11'b000_0110_1111; // {R,W,LC,SC,LM,LG}
      4'b1001: shape = 11'b000_0111_1111; // {R,W,LC,SC,SL,LM,LG}
      4'b1010: shape = 11'b000_1000_0001; // {R,X}
      4'b1011: shape = 11'b000_1010_0101; // {R,X,LC,LG}
      4'b1100: shape = 11'b000_1110_0101; // {R,X,LC,LM,LG}
      4'b1101: shape = 11'b100_1110_0101; // {R,X,LC,LM,LG,ASR}
      4'b1110: shape = 11'b001_0000_0000; // {SE}
      4'b1111: shape = 11'b010_0000_0000; // {US}
      default: shape = 11'b000_0000_0000;
    endcase
    return {shape, code[4]};
  endfunction

  // Choose the largest admitted subset of want. Equal-sized sets tie on
  // the lower codepoint, so table order is part of the freeze.
  // The global bit changes every candidate's size equally. Search nonempty
  // local shapes once, then restore that bit.
  function automatic cap_perms_code_t perms_narrow(cap_perms_t want);
    cap_perms_code_t best;
    int signed best_n;
    cap_perms_t set;
    int signed n;
    best = PermsNone;
    best_n = 0;
    for (int unsigned i = 1; i < 16; i++) begin
      set = perms_expand(cap_perms_code_t'(i));
      n = int'($countones(set));
      if (((set & want) == set) && (n > best_n)) begin
        best = cap_perms_code_t'(i);
        best_n = n;
      end
    end
    if (want[PermGlobal]) best |= PermsGlobalBit;
    return best;
  endfunction

  function automatic cap_perms_t get_cap_perms(capability_t cap);
    return perms_expand(cap.perms);
  endfunction

  // Accessors index the expanded bitmap. The stored code confines every
  // derivation to the enumerated permission sets.
  function automatic logic cap_global(capability_t c);
    return get_cap_perms(c)[PermGlobal];
  endfunction
  function automatic logic cap_permit_load(capability_t c);
    return get_cap_perms(c)[PermLoad];
  endfunction
  function automatic logic cap_permit_store(capability_t c);
    return get_cap_perms(c)[PermStore];
  endfunction
  function automatic logic cap_load_cap(capability_t c);
    return get_cap_perms(c)[PermLoadCap];
  endfunction
  function automatic logic cap_store_cap(capability_t c);
    return get_cap_perms(c)[PermStoreCap];
  endfunction
  function automatic logic cap_store_local_cap(capability_t c);
    return get_cap_perms(c)[PermStoreLocal];
  endfunction
  function automatic logic cap_load_global(capability_t c);
    return get_cap_perms(c)[PermLoadGlobal];
  endfunction
  function automatic logic cap_load_mutable(capability_t c);
    return get_cap_perms(c)[PermLoadMutable];
  endfunction
  function automatic logic cap_permit_execute(capability_t c);
    return get_cap_perms(c)[PermExecute];
  endfunction
  function automatic logic cap_permit_seal(capability_t c);
    return get_cap_perms(c)[PermSeal];
  endfunction
  function automatic logic cap_permit_unseal(capability_t c);
    return get_cap_perms(c)[PermUnseal];
  endfunction
  function automatic logic cap_access_system_regs(capability_t c);
    return get_cap_perms(c)[PermAsr];
  endfunction

  // Intersect the requested mask with cap's permissions before calling.
  // The search returns a subset of want, which preserves monotonicity only
  // when want is already a subset of cap's permissions.
  // [setCapPerms](../model/model/core/cap_common.sail#setCapPerms)
  function automatic capability_t set_cap_perms(capability_t cap, cap_perms_t want);
    capability_t ret = cap;
    ret.perms = perms_narrow(want);
    return ret;
  endfunction

  // 5. Encode and decode. The explicit exponent field replaces the upstream
  // internal-exponent flag and mantissa bits. A zero field gives the denormal
  // case (effective exponent zero, length mantissa below half). Field k+1
  // gives the normalized case at exponent k.
  //
  // With requested top <= 2^CapAddrWidth, the encoded exponent fits. Past
  // that top, set_cap_bounds can return 31 and the five-bit encoding of
  // 31 + 1 reads back as denormal. Section 8 clamps the bounds decode.
  // R-15-007a owns the requested-top domain.

  function automatic enc_capability_t cap_bits_to_enc(cap_bits_t c);
    enc_capability_t ret;
    ret.perms   = c[63:59];
    ret.otype   = c[58:55];
    ret.e_field = c[54:50];
    ret.b       = c[49:42];
    ret.t       = c[41:36];
    ret.address = c[35:0];
    return ret;
  endfunction

  function automatic cap_bits_t enc_to_cap_bits(enc_capability_t cap);
    return {cap.perms, cap.otype, cap.e_field, cap.b, cap.t, cap.address};
  endfunction

  function automatic capability_t enc_to_capability(logic tag, enc_capability_t c);
    capability_t ret;
    logic        normalized;
    logic [1:0]  len_msbs;
    logic [1:0]  carry_out;
    logic [1:0]  t_top2;
    normalized = c.e_field != '0;
    len_msbs = normalized ? 2'b01 : 2'b00;
    // Recover T's high bits from B's high bits, the case's implied length
    // bits and the B + len carry (T's low bits are below B's).
    carry_out = (c.t < c.b[CapStoredTWidth-1:0]) ? 2'b01 : 2'b00;
    t_top2 = c.b[CapMantissaWidth-1:CapMantissaWidth-2] + len_msbs + carry_out;
    ret.tag        = tag;
    ret.perms      = c.perms;
    ret.normalized = normalized;
    ret.e          = normalized ? (c.e_field - 5'd1) : '0;
    ret.b          = c.b;
    ret.t          = {t_top2, c.t};
    ret.otype      = c.otype;
    ret.address    = c.address;
    return ret;
  endfunction

  function automatic enc_capability_t capability_to_enc(capability_t cap);
    enc_capability_t ret;
    ret.perms   = cap.perms;
    ret.otype   = cap.otype;
    ret.e_field = cap.normalized ? (cap.e + 5'd1) : '0;
    ret.b       = cap.b;
    ret.t       = cap.t[CapStoredTWidth-1:0];
    ret.address = cap.address;
    return ret;
  endfunction

  function automatic cap_bits_t capability_to_bits(capability_t cap);
    return enc_to_cap_bits(capability_to_enc(cap));
  endfunction

  function automatic capability_t cap_bits_to_capability(logic tag, cap_bits_t c);
    return enc_to_capability(tag, cap_bits_to_enc(c));
  endfunction

  // 6. Reset capabilities. The permission lattice requires separate execute
  // and store roots. RootCodeCap resets PCC and the trap capabilities.
  // RootDataCap includes store-local so narrowing can derive stack authority.

  localparam cap_e_t   CapResetE = cap_e_t'(CapMaxE);
  localparam cap_mant_t CapResetT = {2'b01, {(CapMantissaWidth - 2){1'b0}}};

  localparam capability_t NullCap = '{
      tag:        1'b0,
      perms:      PermsNone,
      normalized: 1'b1,
      e:          CapResetE,
      b:          '0,
      t:          CapResetT,
      otype:      OTypeUnsealed,
      address:    '0
  };

  localparam capability_t RootCodeCap = '{
      tag:        1'b1,
      perms:      PermsCodeRootAsr | PermsGlobalBit,
      normalized: 1'b1,
      e:          CapResetE,
      b:          '0,
      t:          CapResetT,
      otype:      OTypeUnsealed,
      address:    '0
  };

  localparam capability_t RootDataCap = '{
      tag:        1'b1,
      perms:      PermsStack | PermsGlobalBit,
      normalized: 1'b1,
      e:          CapResetE,
      b:          '0,
      t:          CapResetT,
      otype:      OTypeUnsealed,
      address:    '0
  };

  // Reset grants the seal and unseal roots in c2 and c3. These global
  // denormal capabilities at exponent zero name object types only, with
  // bounds [0, CapMaxOType + 1) and cursor zero (R-15-007p).
  localparam capability_t RootSealCap = '{
      tag:        1'b1,
      perms:      PermsSeal | PermsGlobalBit,
      normalized: 1'b0,
      e:          '0,
      b:          '0,
      t:          cap_mant_t'(CapMaxOType + 1),
      otype:      OTypeUnsealed,
      address:    '0
  };

  localparam capability_t RootUnsealCap = '{
      tag:        1'b1,
      perms:      PermsUnseal | PermsGlobalBit,
      normalized: 1'b0,
      e:          '0,
      b:          '0,
      t:          cap_mant_t'(CapMaxOType + 1),
      otype:      OTypeUnsealed,
      address:    '0
  };

  // 7. Memory interface. XOR with NULL in both directions makes an all-zero
  // granule read as canonical NULL. NULL's zero address leaves the low 36 bits
  // unchanged, preserving both views of an address in the merged file.
  // Curation must add this XOR to the imported load path for zeroization.
  // [Load path delta](../docs/hardware/rtl-reparameterization-delta.md#25-behaviour-the-frozen-format-requires-and-the-imported-tree-does-not-have)

  // Pack NULL directly so the mask follows CapResetE, whose encoded value
  // is the reset exponent plus one.
  // [null_cap_bits](../model/model/core/cap_common.sail#null_cap_bits)
  localparam cap_bits_t NullCapBits = capability_to_bits(NullCap);

  function automatic cap_bits_t capability_to_mem_bits(capability_t cap);
    return capability_to_bits(cap) ^ NullCapBits;
  endfunction

  function automatic capability_t mem_bits_to_capability(logic tag, cap_bits_t b);
    return cap_bits_to_capability(tag, b ^ NullCapBits);
  endfunction

  // An integer write fills the 64 data bits without authority. The capability
  // view takes its address from the low 36 bits.
  function automatic capability_t int_to_cap(logic [Xlen-1:0] v);
    return mem_bits_to_capability(1'b0, v[CapWidth-1:0]);
  endfunction

  // Tag-clearing address derivations use this physical-range predicate.
  function automatic logic addr_in_range(logic [Xlen-1:0] addr);
    return addr[Xlen-1:CapAddrWidth] == '0;
  endfunction

  // 8. Bounds decode. CHERI Concentrate uses three-bit representable-limit
  // comparisons at these widths. R-15-007a owes correspondence with the
  // imported full-mantissa formulation.
  //
  // get_cap_bounds implements Sail's getCapBoundsBits. SystemVerilog
  // also uses the bits-valued versions of the top and offset getters
  // because Sail's unbounded integers have no SystemVerilog counterpart.

  // Wide enough to hold `(a_top + correction) << (CapMantissaWidth + E)` before
  // the truncation to CapLenWidth discards its overflow.
  localparam int unsigned BoundsWide = 96;

  // Compute (a_top + correction) @ mantissa @ zeros(E) with shift and OR.
  // The mantissa fits within the shifted correction term's zero low bits.
  function automatic cap_len_t bounds_term(cap_addr_t a_top, logic [1:0] corr,
                                           cap_mant_t mant, cap_e_t e);
    logic [BoundsWide-1:0] corrected;
    logic [BoundsWide-1:0] high_part;
    logic [BoundsWide-1:0] mant_part;
    logic [BoundsWide-1:0] whole;
    corrected = {{(BoundsWide - CapAddrWidth){1'b0}}, a_top}
              + {{(BoundsWide - 2){corr[1]}}, corr};
    high_part = corrected << (CapMantissaWidth + 32'(e));
    mant_part = {{(BoundsWide - CapMantissaWidth){1'b0}}, mant} << e;
    whole = high_part | mant_part;
    return whole[CapLenWidth-1:0];
  endfunction

  typedef struct packed {
    cap_len_t  top;
    cap_addr_t base;
  } cap_bounds_t;

  function automatic cap_bounds_t get_cap_bounds(capability_t c);
    cap_bounds_t ret;
    cap_e_t     e;
    logic [2:0] a3;
    logic [2:0] b3;
    logic [2:0] t3;
    logic [2:0] r3;
    logic       a_hi;
    logic       b_hi;
    logic       t_hi;
    logic [1:0] corr_base;
    logic [1:0] corr_top;
    cap_addr_t  a_top;
    cap_len_t   base_full;
    cap_len_t   top_full;
    logic [1:0] base2;
    logic [1:0] top2;
    logic [BoundsWide-1:0] shifted;

    e = (c.e > cap_e_t'(CapMaxE)) ? cap_e_t'(CapMaxE) : c.e;

    // The bits needed for the top correction and the representable limit.
    shifted = {{(BoundsWide - CapAddrWidth){1'b0}}, c.address} >> (32'(e) + CapMantissaWidth - 3);
    a3 = shifted[2:0];
    b3 = c.b[CapMantissaWidth-1:CapMantissaWidth-3];
    t3 = c.t[CapMantissaWidth-1:CapMantissaWidth-3];
    r3 = b3 - 3'b001; // wraps

    // Do address, base and top lie in the R-aligned region above the one holding R?
    a_hi = (a3 < r3);
    b_hi = (b3 < r3);
    t_hi = (t3 < r3);

    // Region corrections for top and base relative to a, each in {-1, 0, +1}.
    corr_base = {1'b0, b_hi} - {1'b0, a_hi};
    corr_top  = {1'b0, t_hi} - {1'b0, a_hi};

    shifted = {{(BoundsWide - CapAddrWidth){1'b0}}, c.address} >> (32'(e) + CapMantissaWidth);
    a_top = shifted[CapAddrWidth-1:0];

    base_full = bounds_term(a_top, corr_base, c.b, e);
    top_full  = bounds_term(a_top, corr_top,  c.t, e);

    // Below CapMaxE - 1, flip the top MSB when base and top span more than
    // one address space to correct representable-space wrap.
    base2 = {1'b0, base_full[CapAddrWidth-1]};
    top2  = top_full[CapAddrWidth:CapAddrWidth-1];
    if ((e < cap_e_t'(CapMaxE - 1)) && ((top2 - base2) > 2'd1)) begin
      top_full[CapAddrWidth] = ~top_full[CapAddrWidth];
    end

    ret.base = base_full[CapAddrWidth-1:0];
    ret.top  = top_full;
    return ret;
  endfunction

  // Check XLEN-wide effective addresses to prevent out-of-range aliasing.
  function automatic logic in_cap_bounds(capability_t cap, logic [Xlen-1:0] addr,
                                         logic [Xlen-1:0] size);
    cap_bounds_t bounds;
    logic [Xlen:0] a;
    logic [Xlen:0] top;
    logic [Xlen:0] base;
    bounds = get_cap_bounds(cap);
    a    = {1'b0, addr};
    base = {{(Xlen + 1 - CapAddrWidth){1'b0}}, bounds.base};
    top  = {{(Xlen + 1 - CapLenWidth){1'b0}}, bounds.top};
    return (a >= base) && ((a + {1'b0, size}) <= top);
  endfunction

  function automatic capability_t clear_tag_if(capability_t cap, logic cond);
    capability_t ret = cap;
    ret.tag = cap.tag & ~cond;
    return ret;
  endfunction

  function automatic capability_t clear_tag(capability_t cap);
    capability_t ret = cap;
    ret.tag = 1'b0;
    return ret;
  endfunction

  function automatic capability_t clear_tag_if_sealed(capability_t cap);
    return clear_tag_if(cap, is_cap_sealed(cap));
  endfunction

  // 9. Decoded quantities. Bounds, length and offset share the decoder.
  // The offset wraps at 2^36 before widening to XLEN.
  // [getCapOffsetBits](../model/model/core/cap_common.sail#getCapOffsetBits)

  // Widen the 36-bit address to XLEN for the effective-address check (R-15-002a).
  function automatic logic [Xlen-1:0] cap_addr_bits(capability_t c);
    return {{(Xlen - CapAddrWidth){1'b0}}, c.address};
  endfunction

  function automatic cap_addr_t get_cap_base(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return bounds.base;
  endfunction

  function automatic logic [Xlen-1:0] get_cap_base_bits(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return {{(Xlen - CapAddrWidth){1'b0}}, bounds.base};
  endfunction

  function automatic cap_len_t get_cap_top_bits(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return bounds.top;
  endfunction

  function automatic logic [Xlen-1:0] get_cap_offset_bits(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return {{(Xlen - CapAddrWidth){1'b0}}, (c.address - bounds.base)};
  endfunction

  function automatic cap_addr_t get_cap_cursor(capability_t c);
    return c.address;
  endfunction

  // Tagged capabilities have top >= base. For the untagged encodings with
  // top < base, subtraction wraps at 2^CapLenWidth (37 bits).
  // [getCapLength](../model/model/core/cap_common.sail#getCapLength)
  function automatic cap_len_t get_cap_length(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return bounds.top - {1'b0, bounds.base};
  endfunction

  // A malformed encoding decodes to top < base, violating the invariant
  // that [getCapLength](../model/model/core/cap_common.sail#getCapLength) asserts for tagged values.
  // The cross-check covers all 19-bit bounds encodings. R-15-007a still owes
  // the characterization of malformed encodings at these widths.
  function automatic logic cap_bounds_malformed(capability_t c);
    cap_bounds_t bounds = get_cap_bounds(c);
    return bounds.top < {1'b0, bounds.base};
  endfunction

  function automatic logic cap_bounds_equal(capability_t c1, capability_t c2);
    cap_bounds_t a = get_cap_bounds(c1);
    cap_bounds_t b = get_cap_bounds(c2);
    return (a.base == b.base) && (a.top == b.top);
  endfunction

  // 10. Bounds construction. This is CHERI Concentrate's ideal narrowing
  // with explicit exponent bits and intact mantissas.
  // [setCapBounds](../model/model/core/cap_common.sail#setCapBounds)
  // [Format delta](../docs/hardware/rtl-reparameterization-delta.md#21-the-format-package)
  //
  // Ordering matters for the exactness verdict:
  // - Preserve norm from before any exponent increment, even in the denormal case.
  // - On increment, read B's lost bit before recomputing B and T's lost bit
  //   after the earlier rounding of T. Round recomputed T using that updated flag.
  // - An increment can return CapMaxE + 1. The encoder truncates 32 to zero
  //   and the bounds decode applies its clamp. R-15-007a owns reachability.
  //
  // The csetbounds helper returns the new capability and exactness. Rounding
  // encloses the requested interval. The ISA excludes CSetBoundsExact (R-15-007k, R-08-011).

  // Four derivations return the resulting capability and a status
  // (exactness or representability), matching the model's pairs.
  typedef struct packed {
    logic        ok;
    capability_t cap;
  } cap_result_t;

  // Count leading zeros over length[cap_addr_width .. cap_mantissa_width - 1].
  // A zero slice returns CapMaxE, selecting exponent zero.
  function automatic int unsigned count_leading_zeros_len(logic [CapMaxE-1:0] v);
    int unsigned n;
    n = CapMaxE;
    // Ascending order leaves the highest set bit's answer.
    for (int unsigned i = 0; i < CapMaxE; i++) begin
      if (v[i]) begin
        n = (CapMaxE - 1) - i;
      end
    end
    return n;
  endfunction

  function automatic cap_result_t set_cap_bounds(capability_t cap, cap_addr_t base,
                                                 cap_len_t top);
    cap_result_t ret;
    cap_len_t    ext_base;
    cap_len_t    length;
    cap_len_t    mask_lo;
    int unsigned e;
    logic        norm;
    cap_mant_t   b_bits;
    cap_mant_t   t_bits;
    cap_mant_t   len_mant;
    logic        lost_base;
    logic        lost_top;
    logic        inc_e;

    ext_base = {1'b0, base};
    length   = top - ext_base;

    // Place the length's highest bit second from the mantissa top.
    e = CapMaxE - count_leading_zeros_len(length[CapLenWidth-1:CapMantissaWidth-1]);

    // A denormal has exponent zero and length below half the mantissa range.
    norm = (e != 0) || (length[CapMantissaWidth-2] == 1'b1);

    b_bits  = cap_mant_t'(base >> e);
    t_bits  = cap_mant_t'(top >> e);

    // The bits the shift drops, against which significance is decided.
    mask_lo   = ~({CapLenWidth{1'b1}} << e);
    lost_base = |(ext_base & mask_lo);
    lost_top  = |(top & mask_lo);
    inc_e     = 1'b0;

    // Round T up for lost bits. The decode handles wrap where B exceeds T.
    if (lost_top) begin
      t_bits = t_bits + 8'd1;
    end

    // Check if rounding T grew the expected 0b01 length prefix.
    len_mant = t_bits - b_bits;
    if (len_mant[CapMantissaWidth-1] == 1'b1) begin
      inc_e     = 1'b1;
      lost_base = lost_base | b_bits[0];
      lost_top  = lost_top | t_bits[0];
      b_bits    = cap_mant_t'(base >> (e + 1));
      t_bits    = cap_mant_t'(top >> (e + 1)) + (lost_top ? 8'd1 : 8'd0);
    end

    ret.cap            = cap;
    ret.cap.address    = base;
    ret.cap.e          = cap_e_t'(inc_e ? (e + 1) : e);
    ret.cap.b          = b_bits;
    ret.cap.t          = t_bits;
    ret.cap.normalized = norm;
    ret.ok             = ~(lost_base | lost_top);
    return ret;
  endfunction

  // 11. Representability. An unrepresentable move clears the tag, deferring
  // the fault to dereference (R-15-007h).
  // [setCapAddr](../model/model/core/cap_common.sail#setCapAddr) compares two
  // decoded bounds exactly. Offset setters use a representable-limit check
  // on the increment. The imported is_offset_in_range always returns zero.
  // [Format delta](../docs/hardware/rtl-reparameterization-delta.md#21-the-format-package)

  // Interpret i as a signed address-width increment. This fast check
  // uses the raw exponent. E >= CapMaxE - 2 covers the whole address space.
  // [fastRepCheck](../model/model/core/cap_common.sail#fastRepCheck)
  function automatic logic fast_rep_check(capability_t c, cap_addr_t i);
    logic        ret;
    int unsigned e;
    cap_addr_t   i_top;
    cap_mant_t   i_mid;
    cap_mant_t   a_mid;
    logic [2:0]  b3;
    logic [2:0]  r3;
    cap_mant_t   r_full;
    cap_mant_t   diff;
    cap_mant_t   diff1;

    e = 32'(c.e);
    if (e >= (CapMaxE - 2)) begin
      ret = 1'b1;
    end else begin
      // i_top encodes sign and range relative to 2^(E+MW). Only 0 and -1 fit.
      i_top  = cap_addr_t'($signed(i) >>> (e + CapMantissaWidth));
      i_mid  = cap_mant_t'(i >> e);
      a_mid  = cap_mant_t'(c.address >> e);
      b3     = c.b[CapMantissaWidth-1:CapMantissaWidth-3];
      r3     = b3 - 3'b001;
      r_full = {r3, {(CapMantissaWidth - 3){1'b0}}};
      diff   = r_full - a_mid;
      diff1  = diff - 8'd1;
      if (i_top == '0) begin
        ret = i_mid < diff1;
      end else if (&i_top) begin
        ret = (i_mid >= diff) && (r_full != a_mid);
      end else begin
        ret = 1'b0;
      end
    end
    return ret;
  endfunction

  function automatic cap_result_t set_cap_addr(capability_t c, logic [Xlen-1:0] addr);
    cap_result_t ret;
    ret.cap         = c;
    ret.cap.address = addr[CapAddrWidth-1:0];
    ret.ok          = addr_in_range(addr) & cap_bounds_equal(c, ret.cap);
    return ret;
  endfunction

  // Clear the tag for an unrepresentable move or an immovable sealed input.
  function automatic capability_t set_cap_addr_checked(capability_t c,
                                                       logic [Xlen-1:0] addr);
    cap_result_t moved = set_cap_addr(c, addr);
    return clear_tag_if(moved.cap, ~moved.ok | is_cap_sealed(c));
  endfunction

  // Check the offset's range separately from representability of the wrapped
  // address it produces relative to base.
  function automatic cap_result_t set_cap_offset(capability_t c,
                                                 logic [Xlen-1:0] offset);
    cap_result_t ret;
    cap_bounds_t bounds;
    cap_addr_t   new_address;
    bounds          = get_cap_bounds(c);
    new_address     = bounds.base + offset[CapAddrWidth-1:0];
    ret.cap         = c;
    ret.cap.address = new_address;
    ret.ok          = addr_in_range(offset)
                      & fast_rep_check(c, new_address - c.address);
    return ret;
  endfunction

  function automatic capability_t set_cap_offset_checked(capability_t c,
                                                         logic [Xlen-1:0] offset);
    cap_result_t moved = set_cap_offset(c, offset);
    return clear_tag_if(moved.cap, ~moved.ok | is_cap_sealed(c));
  endfunction

  // Wrap the delta at address width and check only representability.
  function automatic cap_result_t inc_cap_offset(capability_t c,
                                                 logic [Xlen-1:0] delta);
    cap_result_t ret;
    cap_addr_t   d;
    d               = delta[CapAddrWidth-1:0];
    ret.cap         = c;
    ret.cap.address = c.address + d;
    ret.ok          = fast_rep_check(c, d);
    return ret;
  endfunction

  // PCC relocation is absent. The integer PC is the widened address (R-15-001c).
  function automatic logic [Xlen-1:0] cap_to_integer_pc(capability_t cap);
    return cap_addr_bits(cap);
  endfunction

  function automatic capability_t update_cap_with_integer_pc(capability_t cap,
                                                             logic [Xlen-1:0] pc);
    return set_cap_addr_checked(cap, pc);
  endfunction

endpackage

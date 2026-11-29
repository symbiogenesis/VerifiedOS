// SPDX-License-Identifier: Apache-2.0
//
// The scalar observation inputs to [the version-2 writer](vos_rvfi_frame_v2.sv).

package vos_rvfi_frame_v2_pkg;
  localparam int MaxMemoryBytes = 64;

  typedef enum logic [2:0] {
    RegisterWrite, SpecialWrite, CsrWrite, MemoryRead, MemoryWrite, Trap
  } effect_kind_t;

  typedef struct packed {
    effect_kind_t kind;
    // Register number for X/S or CSR address for C.
    logic [11:0] index;
    logic tag;
    logic [63:0] address;
    logic [4:0] address_digits;
    logic [6:0] byte_width;
    // X/S supply their memory encoding. T supplies the interrupt bit and cause
    // in the low word. R/W supply the byte_width low bytes.
    logic [8*MaxMemoryBytes-1:0] value;
  } effect_t;
endpackage

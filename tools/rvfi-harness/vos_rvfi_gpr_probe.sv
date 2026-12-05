// SPDX-License-Identifier: Apache-2.0
//
// Observe each write at the staged scalar register file on the same edge
// as the [version-2 writer](vos_rvfi_frame_v2.sv).
module vos_rvfi_gpr_probe #(
    parameter int unsigned Ports = 1,
    parameter int unsigned DataWidth = $bits(cva6_cheri_pkg::cap_reg_t),
    parameter bit Gpr = 1
) (
    input logic rst_ni,
    input logic [Ports-1:0] we_i,
    input logic [Ports-1:0][4:0] waddr_i,
    input logic [Ports-1:0][DataWidth-1:0] wdata_i
);
  import cva6_cheri_pkg::*;
  import vos_rvfi_frame_v2_pkg::*;

  logic [Ports-1:0] written;
  effect_t effect [Ports];
  if (Gpr && DataWidth != $bits(cap_reg_t)) begin : gen_wrong_width
    initial $fatal(1, "GPR probe needs the complete capability register");
  end
  for (genvar p = 0; p < Ports; p++) begin : gen_effect
    capw_t encoded;
    assign encoded = cap_reg_to_cap_mem(cap_reg_t'(wdata_i[p]));
    assign written[p] = Gpr && rst_ni && we_i[p] && waddr_i[p] != 0;
    assign effect[p] = '{kind: RegisterWrite, index: 12'(waddr_i[p]),
                         tag: encoded[CTLEN-1], value: (8*MaxMemoryBytes)'(encoded[63:0]),
                         default: '0};
  end
endmodule

// The integer/capability file hardwires x0. The separate floating-point
// file, when present, has an ordinary writable register at index zero.
bind ariane_regfile vos_rvfi_gpr_probe #(
    .Ports(CVA6Cfg.NrCommitPorts), .DataWidth(DATA_WIDTH), .Gpr(ZERO_REG_ZERO)
) vos_gpr_probe (.rst_ni, .we_i, .waddr_i, .wdata_i);

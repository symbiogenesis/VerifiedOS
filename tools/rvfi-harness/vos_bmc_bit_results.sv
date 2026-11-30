// SPDX-License-Identifier: Apache-2.0

// RV64 register results for the permutation and conditional-zero smoke cases.
module vos_bmc_bit_results (
  input  logic [63:0] rs1,
  input  logic [63:0] rs2,
  output logic [63:0] xperm4_result,
  output logic [63:0] xperm8_result,
  output logic [63:0] czero_eqz_result,
  output logic [63:0] czero_nez_result
);
  for (genvar lane = 0; lane < 16; lane++) begin : gen_nibbles
    logic [3:0] index;
    assign index = rs2[4*lane +: 4];
    assign xperm4_result[4*lane +: 4] = rs1[{index, 2'b0} +: 4];
  end

  for (genvar lane = 0; lane < 8; lane++) begin : gen_bytes
    logic [7:0] index;
    assign index = rs2[8*lane +: 8];
    assign xperm8_result[8*lane +: 8] = index[7:3] == 0 ? rs1[{index[2:0], 3'b0} +: 8] : '0;
  end

  assign czero_eqz_result = rs2 == 0 ? '0 : rs1;
  assign czero_nez_result = rs2 == 0 ? rs1 : '0;
endmodule

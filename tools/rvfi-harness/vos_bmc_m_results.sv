// SPDX-License-Identifier: Apache-2.0

// RV64 register results for the M-extension forms whose smoke references need
// replacement. The caller supplies the instruction and RVFI writeback checks.
module vos_bmc_m_results (
  input  logic [63:0] rs1,
  input  logic [63:0] rs2,
  output logic [63:0] div_result,
  output logic [63:0] rem_result,
  output logic [63:0] divw_result,
  output logic [63:0] remw_result,
  output logic [63:0] remuw_result
);
  localparam logic [63:0] MIN64 = 64'h8000_0000_0000_0000;
  localparam logic [31:0] MIN32 = 32'h8000_0000;

  logic signed [63:0] dividend, divisor, quotient, remainder;
  logic signed [31:0] dividend_word, divisor_word, quotient_word, remainder_word;
  logic [31:0] dividend_uword, divisor_uword, remainder_uword;
  logic overflow, overflow_word;
  logic [31:0] divw_bits, remw_bits, remuw_bits;

  assign dividend = $signed(rs1);
  assign divisor = $signed(rs2);
  assign dividend_uword = rs1[31:0];
  assign divisor_uword = rs2[31:0];
  assign dividend_word = $signed(dividend_uword);
  assign divisor_word = $signed(divisor_uword);

  // Evaluate signed arithmetic separately from the unsigned result selection.
  assign quotient = dividend / divisor;
  assign remainder = dividend % divisor;
  assign quotient_word = dividend_word / divisor_word;
  assign remainder_word = dividend_word % divisor_word;
  assign remainder_uword = dividend_uword % divisor_uword;

  assign overflow = rs1 == MIN64 && rs2 == '1;
  assign overflow_word = dividend_uword == MIN32 && divisor_uword == '1;
  assign div_result = rs2 == 0 ? '1 : overflow ? MIN64 : quotient;
  assign rem_result = rs2 == 0 ? rs1 : overflow ? '0 : remainder;
  assign divw_bits = divisor_uword == 0 ? '1 : overflow_word ? MIN32 : quotient_word;
  assign remw_bits = divisor_uword == 0 ? dividend_uword : overflow_word ? '0 : remainder_word;
  assign remuw_bits = divisor_uword == 0 ? dividend_uword : remainder_uword;

  assign divw_result = {{32{divw_bits[31]}}, divw_bits};
  assign remw_result = {{32{remw_bits[31]}}, remw_bits};
  assign remuw_result = {{32{remuw_bits[31]}}, remuw_bits};
endmodule

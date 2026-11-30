// SPDX-License-Identifier: Apache-2.0

module vos_bmc_m_results_tb;
  logic [63:0] rs1, rs2;
  logic [63:0] div_result, rem_result, divw_result, remw_result, remuw_result;

  vos_bmc_m_results dut (
    .rs1(rs1), .rs2(rs2), .div_result(div_result), .rem_result(rem_result),
    .divw_result(divw_result), .remw_result(remw_result), .remuw_result(remuw_result)
  );

  task automatic check_result(string mnemonic, logic [63:0] actual, logic [63:0] expected);
    if (actual !== expected)
      $fatal(1, "%s %h %h: expected %h, got %h", mnemonic, rs1, rs2, expected, actual);
  endtask

  task automatic check_full(logic [63:0] left, right, quotient, remainder);
    rs1 = left;
    rs2 = right;
    #1;
    check_result("div", div_result, quotient);
    check_result("rem", rem_result, remainder);
  endtask

  task automatic check_word(logic [63:0] left, right, quotient, remainder, unsigned_remainder);
    rs1 = left;
    rs2 = right;
    #1;
    check_result("divw", divw_result, quotient);
    check_result("remw", remw_result, remainder);
    check_result("remuw", remuw_result, unsigned_remainder);
  endtask

  initial begin
    check_full(64'd7, 64'd3, 64'd2, 64'd1);
    check_full(-64'd7, 64'd3, -64'd2, -64'd1);
    check_full(64'd7, -64'd3, -64'd2, 64'd1);
    check_full(-64'd7, -64'd3, 64'd2, -64'd1);
    check_full(64'h8000_0000_0000_0000, -64'd1, 64'h8000_0000_0000_0000, 64'd0);
    check_full(-64'd7, 64'd0, -64'd1, -64'd7);

    // The high words have no effect, even when only the low divisor is zero.
    check_word(64'h1234_5678_ffff_fff9, 64'h8765_4321_0000_0003, -64'd2, -64'd1, 64'd0);
    check_word(64'd7, 64'hffff_fffd, -64'd2, 64'd1, 64'd7);
    check_word(64'hffff_fff9, 64'hffff_fffd, 64'd2, -64'd1, -64'd7);
    check_word(64'h1234_5678_8000_0000, 64'hffff_ffff, -64'h8000_0000, 64'd0, -64'h8000_0000);
    check_word(64'h1234_5678_ffff_fff9, 64'h0000_0001_0000_0000, -64'd1, -64'd7, -64'd7);
    check_word(64'h1234_5678_ffff_fff9, 64'd0, -64'd1, -64'd7, -64'd7);

    $display("ok RV64M smoke reference results");
    $finish;
  end
endmodule

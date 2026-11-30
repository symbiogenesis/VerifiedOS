// SPDX-License-Identifier: Apache-2.0

module vos_bmc_bit_results_tb;
  logic [63:0] rs1, rs2;
  logic [63:0] xperm4_result, xperm8_result, czero_eqz_result, czero_nez_result;

  vos_bmc_bit_results dut (.*);

  task automatic check_result(string mnemonic, logic [63:0] actual, logic [63:0] expected);
    if (actual !== expected)
      $fatal(1, "%s %h %h: expected %h, got %h", mnemonic, rs1, rs2, expected, actual);
  endtask

  task automatic drive(logic [63:0] left, right);
    rs1 = left;
    rs2 = right;
    #1;
  endtask

  task automatic check_vectors(string path);
    integer fd, count, parsed;
    logic [63:0] left, right, nibbles, bytes, eqz, nez;

    fd = $fopen(path, "r");
    if (fd == 0)
      $fatal(1, "could not open %s", path);
    count = 0;
    parsed = $fscanf(fd, "%h %h %h %h %h %h", left, right, nibbles, bytes, eqz, nez);
    while (parsed == 6) begin
      drive(left, right);
      check_result("xperm4", xperm4_result, nibbles);
      check_result("xperm8", xperm8_result, bytes);
      check_result("czero.eqz", czero_eqz_result, eqz);
      check_result("czero.nez", czero_nez_result, nez);
      count++;
      parsed = $fscanf(fd, "%h %h %h %h %h %h", left, right, nibbles, bytes, eqz, nez);
    end
    if (parsed > 0 || !$feof(fd))
      $fatal(1, "malformed vector at %s:%0d", path, count + 1);
    if (count == 0)
      $fatal(1, "empty vector file %s", path);
    $fclose(fd);
    $display("ok %0d input and expected-result vectors", count);
  endtask

  initial begin
    string vectors;

    // RV64 has 16 nibbles, so even the largest four-bit selector is valid.
    drive(64'hFEDC_BA98_7654_3210, 64'h0123_4567_89AB_CDEF);
    check_result("xperm4", xperm4_result, 64'h0123_4567_89AB_CDEF);
    drive(64'hFEDC_BA98_7654_3210, '1);
    check_result("xperm4", xperm4_result, '1);

    drive(64'hF1_E2_D3_C4_B5_A6_97_88, 64'h00_01_02_03_04_05_06_07);
    check_result("xperm8", xperm8_result, 64'h88_97_A6_B5_C4_D3_E2_F1);
    drive(64'hF1_E2_D3_C4_B5_A6_97_88, 64'hFF_07_08_00_06_80_83_01);
    check_result("xperm8", xperm8_result, 64'h00_F1_00_88_E2_00_00_97);

    drive(64'hFEDC_BA98_7654_3210, '0);
    check_result("czero.eqz", czero_eqz_result, '0);
    check_result("czero.nez", czero_nez_result, rs1);
    drive(64'hFEDC_BA98_7654_3210, 64'h8000_0000_0000_0000);
    check_result("czero.eqz", czero_eqz_result, rs1);
    check_result("czero.nez", czero_nez_result, '0);

    if ($value$plusargs("vectors=%s", vectors))
      check_vectors(vectors);
    $display("ok RV64 permutation and conditional-zero smoke reference results");
    $finish;
  end
endmodule

// SPDX-License-Identifier: Apache-2.0
//
// Exercise the typed inputs of [the version-2 writer](vos_rvfi_frame_v2.sv).

module vos_rvfi_frame_v2_tb;
  import vos_rvfi_frame_v2_pkg::*;

  localparam int MaxEffects = 8;
  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic finish = 1'b0;
  logic [1:0] valid = '0;
  logic [1:0] trap = '0;
  logic [1:0][63:0] order = '0;
  logic [1:0][63:0] pc = '0;
  logic [1:0][63:0] next_pc = '0;
  logic [1:0][31:0] insn = '0;
  logic [1:0][31:0] effect_count = '0;
  effect_t effects[2][MaxEffects];

  vos_rvfi_frame_v2 #(.NRET(2), .MaxEffects(MaxEffects), .Hart(64'h2a)) writer (
      .clk_i(clk),
      .rst_ni(rst_n),
      .finish_i(finish),
      .valid_i(valid),
      .trap_i(trap),
      .order_i(order),
      .pc_i(pc),
      .next_pc_i(next_pc),
      .insn_i(insn),
      .effect_count_i(effect_count),
      .effects_i(effects)
  );

  task automatic tick();
    #1 clk = 1'b1;
    #1 clk = 1'b0;
  endtask

  initial begin
    // Reset discards even an asserted input. Both ports stay idle on the next tick.
    valid[0] = 1'b1;
    tick();
    rst_n = 1'b1;
    valid = '0;
    if ($test$plusargs("unattached-effect")) effect_count[0] = 1;
    tick();

    valid[0] = 1'b1;
    pc[0] = 64'h80000000;
    next_pc[0] = 64'h80000004;
    insn[0] = 32'h00010293;
    effect_count[0] = 7;
    effects[0][0] = '{kind: RegisterWrite, index: 4, default: '0};
    effects[0][1] = '{kind: RegisterWrite, index: 5, tag: 1,
                      value: 512'hc8000000ffff0400, default: '0};
    effects[0][2] = '{kind: MemoryRead, address: 64'h80001000, address_digits: 9,
                      byte_width: 8, tag: 1, value: 512'hc8000000ffff0400, default: '0};
    effects[0][3] = '{kind: MemoryWrite, address: 64'h80002000, address_digits: 9,
                      byte_width: 1, value: 512'h7f, default: '0};
    effects[0][4] = '{kind: MemoryRead, address: 64'h80003000, address_digits: 9,
                      byte_width: 2, value: 512'hcafe, default: '0};
    effects[0][5] = '{kind: MemoryWrite, address: 64'h80004000, address_digits: 9,
                      byte_width: 64, value: (512'hab << 504) | 512'h1a, default: '0};
    effects[0][6] = '{kind: MemoryRead, address: 64'hf123456789abcdef, address_digits: 16,
                      byte_width: 4, value: 512'h01234567, default: '0};
    if ($test$plusargs("extra-effect")) effect_count[0] = MaxEffects + 1;
    if ($test$plusargs("overwidth")) effects[0][5].byte_width = 7'd65;
    if ($test$plusargs("short-address")) effects[0][6].address_digits = 5'd15;
    if ($test$plusargs("wrong-order")) order[0] = 64'd1;
    tick();

    // A trap without valid precedes the second port in the same cycle.
    valid = 2'b10;
    trap = 2'b01;
    order = {64'd2, 64'd1};
    pc = {64'h80000100, 64'h80000004};
    next_pc = {64'h80000104, 64'hffffffff};
    insn = {32'h13, 32'h0};
    effect_count = {32'd1, 32'd4};
    effects[0][0] = '{kind: SpecialWrite, index: 31, tag: 1,
                      value: 512'hc8000000ffff0404, default: '0};
    effects[0][1] = '{kind: CsrWrite, index: 12'h342, value: 512'h1c, default: '0};
    effects[0][2] = '{kind: CsrWrite, index: 12'h343, value: 512'h1b3, default: '0};
    effects[0][3] = '{kind: Trap, value: 512'h800000000000001c, default: '0};
    effects[1][0] = '{kind: SpecialWrite, index: 28, tag: 1,
                      value: 512'hc8000000ffff0410, default: '0};
    tick();

    // Finish shares the third active cycle with a zero-effect retirement.
    trap = '0;
    order[1] = 64'd3;
    pc[1] = 64'h80000104;
    next_pc[1] = 64'h80000108;
    effect_count = '0;
    finish = 1'b1;
    tick();
    tick();
    $finish;
  end
endmodule

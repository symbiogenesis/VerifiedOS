// SPDX-License-Identifier: Apache-2.0
// PIO control wrapper for interfaces/block-device-contract.md.
// The synchronous backend owns medium bytes, tear masks and host persistence.
module vos_block_device #(
  parameter int unsigned BlockBytes = 64,
  parameter int unsigned BlockCount = 2,
  parameter int unsigned ApertureBytes = 4096,
  parameter int unsigned ReadSteps = 2,
  parameter int unsigned WriteSteps = 2,
  parameter int unsigned FlushSteps = 1
) (
  input logic clk_i, reset_i,
  input logic req_valid_i, req_write_i, req_ordinary_i,
  input logic [63:0] req_offset_i, req_data_i,
  input logic [4:0] req_bytes_i,
  output logic rsp_valid_o, rsp_error_o, rsp_tag_o,
  output logic [63:0] rsp_data_o,
  input logic step_i, backend_error_i,
  input logic [BlockBytes*8-1:0] backend_read_i,
  output logic backend_request_o, backend_commit_o, backend_tear_o,
  output logic [1:0] backend_command_o,
  output logic [63:0] backend_block_o,
  output logic [BlockBytes*8-1:0] backend_payload_o
);
  import device_registers_pkg::*;
  import vos_device_regs_pkg::BLK_MAX_BYTES;
  import vos_device_regs_pkg::BLK_MAX_BLOCK_BYTES;
  localparam int unsigned Words = BlockBytes / 8;
  localparam logic [1:0] Idle = 0, Busy = 1, Done = 2, Error = 3;
  localparam logic [1:0] Read = 1, Write = 2, Flush = 3;
  logic [1:0] status_q, command_q;
  logic [2:0] result_q;
  logic [2:0] command_result;
  logic [63:0] block_q, pending_block_q;
  logic [BlockBytes*8-1:0] block_data_q;
  logic [Words-1:0] written_q;
  int unsigned remaining_q;
  logic accepted, data_window, final_step;
  int unsigned word_index;

  initial begin
    if (BlockBytes == 0 || BlockBytes % 8 != 0 || BlockBytes > BLK_MAX_BLOCK_BYTES
        || BlockCount == 0 || 64'(BlockCount) * BlockBytes > 64'(BLK_MAX_BYTES)
        || 64'(ApertureBytes) < BLKDEV_DATA_OFFSET || 64'(BlockBytes) > 64'(ApertureBytes) - BLKDEV_DATA_OFFSET
        || ReadSteps == 0 || WriteSteps == 0 || FlushSteps == 0)
      $fatal(1, "block geometry/service parameters violate the bounded contract");
  end
  assign rsp_valid_o = req_valid_i && !reset_i;
  assign rsp_tag_o = 1'b0;
  assign accepted = rsp_valid_o && !rsp_error_o;
  assign data_window = req_offset_i >= BLKDEV_DATA_OFFSET && req_offset_i < BLKDEV_DATA_OFFSET + 64'(BlockBytes);
  assign word_index = int'((req_offset_i - BLKDEV_DATA_OFFSET) >> 3);
  assign final_step = status_q == Busy && step_i && remaining_q == 1;
  // The host needs to see the request before supplying the completion result.
  assign backend_request_o = !reset_i && final_step;
  assign backend_commit_o = !reset_i && final_step && !backend_error_i;
  assign backend_tear_o = status_q == Busy && command_q == Write
                         && (reset_i || (final_step && backend_error_i));
  assign backend_command_o = command_q;
  assign backend_block_o = pending_block_q;
  // Reset requests a tear with the in-flight bytes before the edge clears them.
  assign backend_payload_o = status_q == Busy && command_q == Write ? block_data_q : '0;

  always_comb begin
    if (req_data_i < 1 || req_data_i > 3) command_result = 1;
    else if (req_data_i != 3 && block_q >= 64'(BlockCount)) command_result = 2;
    else if (req_data_i == 2 && !(&written_q)) command_result = 3;
    else command_result = 0;
  end

  always_comb begin
    rsp_error_o = 1'b1;
    rsp_data_o = '0;
    if (rsp_valid_o && !step_i && req_ordinary_i && req_bytes_i == 8
        && req_offset_i[2:0] == 0 && req_offset_i <= 64'(ApertureBytes) - 8) begin
      if (req_write_i) begin
        case (req_offset_i)
          BLKDEV_BLOCK_OFFSET, BLKDEV_COMMAND_OFFSET: rsp_error_o = status_q != Idle;
          BLKDEV_ACK_OFFSET: rsp_error_o = !((status_q == Done || status_q == Error) && req_data_i == 1);
          default: if (data_window) rsp_error_o = status_q != Idle;
        endcase
      end else begin
        case (req_offset_i)
          BLKDEV_VERSION_OFFSET: begin rsp_error_o = 0; rsp_data_o = 1; end
          BLKDEV_BLOCK_BYTES_OFFSET: begin rsp_error_o = 0; rsp_data_o = 64'(BlockBytes); end
          BLKDEV_BLOCK_COUNT_OFFSET: begin rsp_error_o = 0; rsp_data_o = 64'(BlockCount); end
          BLKDEV_STATUS_OFFSET: begin rsp_error_o = 0; rsp_data_o = 64'(status_q); end
          BLKDEV_RESULT_OFFSET: begin rsp_error_o = 0; rsp_data_o = 64'(result_q); end
          BLKDEV_BLOCK_OFFSET: begin rsp_error_o = 0; rsp_data_o = block_q; end
          default: if (data_window && status_q == Done && command_q == Read) begin
            rsp_error_o = 0;
            rsp_data_o = block_data_q[word_index*64 +: 64];
          end
        endcase
      end
    end
  end

  task automatic clear_volatile;
    status_q <= Idle;
    result_q <= 0;
    block_q <= 0;
    pending_block_q <= 0;
    block_data_q <= '0;
    written_q <= '0;
    command_q <= 0;
    remaining_q <= 0;
  endtask

  always_ff @(posedge clk_i) begin
    if (reset_i) clear_volatile();
    else begin
      if (status_q == Busy && step_i) begin
        if (remaining_q > 1) remaining_q <= remaining_q - 1;
        else begin
          remaining_q <= 0;
          status_q <= backend_error_i ? Error : Done;
          result_q <= backend_error_i ? 3'd4 : 3'd0;
          block_data_q <= !backend_error_i && command_q == Read ? backend_read_i : '0;
        end
      end
      if (accepted && req_write_i) begin
        case (req_offset_i)
          BLKDEV_ACK_OFFSET: clear_volatile();
          BLKDEV_BLOCK_OFFSET: begin block_q <= req_data_i; block_data_q <= '0; written_q <= '0; end
          BLKDEV_COMMAND_OFFSET: begin
            // [Command acceptance](../interfaces/block-device-contract.md#command-completion-and-error-transitions)
            // closes MMIO access to the bank while the backend owns the payload.
            if (command_result != 0 || req_data_i != 2) block_data_q <= '0;
            written_q <= '0;
            result_q <= command_result;
            if (command_result != 0) status_q <= Error;
            else begin
              status_q <= Busy;
              command_q <= req_data_i[1:0];
              pending_block_q <= block_q;
              case (req_data_i[1:0])
                Read: remaining_q <= ReadSteps;
                Write: remaining_q <= WriteSteps;
                Flush: remaining_q <= FlushSteps;
                default: remaining_q <= 0;
              endcase
            end
          end
          default: if (data_window) begin
            block_data_q[word_index*64 +: 64] <= req_data_i;
            written_q[word_index] <= 1'b1;
          end
        endcase
      end
    end
  end
endmodule

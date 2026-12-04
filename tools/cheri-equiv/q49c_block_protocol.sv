// SPDX-License-Identifier: Apache-2.0
module q49c_block_protocol
  import vos_soc_map_pkg::*;
(
  input logic clk_i, reset_i, request_i, write_i, step_i, backend_error_i,
  input logic [VosPhysAddrBits-1:0] address_i,
  input logic [4:0] bytes_i,
  input logic [63:0] data_i,
  output logic aperture_o, dtb_o, memory_o, route_error_o,
  output logic [$clog2(VosApertureCount)-1:0] endpoint_o,
  output logic response_o, fault_o, tag_o,
  output logic [63:0] data_o,
  output logic backend_request_o, commit_o, tear_o,
  output logic [1:0] command_o,
  output logic [63:0] block_o, payload_o
);
  localparam logic [63:0] BlockBase = VosApertures[VosApBlkdev].base;
  localparam int unsigned ApertureBytes = int'(VosApertures[VosApBlkdev].size);

  vos_device_route route(.addr_i(address_i), .bytes_i, .write_i,
    .fetch_i(1'b0), .ordinary_i(1'b1), .aperture_o, .dtb_o, .memory_o,
    .error_o(route_error_o), .aperture_index_o(endpoint_o));

  vos_block_device #(.BlockBytes(8), .BlockCount(1), .ApertureBytes(ApertureBytes),
    .WriteSteps(2)) device(.clk_i, .reset_i,
    .req_valid_i(request_i && aperture_o && endpoint_o == ($clog2(VosApertureCount))'(VosApBlkdev)),
    .req_write_i(write_i), .req_ordinary_i(1'b1),
    .req_offset_i(64'(address_i) - BlockBase), .req_data_i(data_i), .req_bytes_i(bytes_i),
    .rsp_valid_o(response_o), .rsp_error_o(fault_o), .rsp_tag_o(tag_o), .rsp_data_o(data_o),
    .step_i, .backend_error_i, .backend_read_i('0),
    .backend_request_o, .backend_commit_o(commit_o), .backend_tear_o(tear_o),
    .backend_command_o(command_o), .backend_block_o(block_o), .backend_payload_o(payload_o));
endmodule

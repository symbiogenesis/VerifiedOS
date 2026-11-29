// SPDX-License-Identifier: Apache-2.0
//
// Region and aperture hits report independent containment of the full physical
// access. Check the matched region's PMA before routing.
// [The route module](vos_device_route.sv) handles permitted unclaimed IO.
// [Routing contract](../docs/hardware/platform-device-contracts.md#unclaimed-io-and-the-attested-device-tree)
// SoC agreement requires Sail fallback alignment and core-facing integration.

module vos_soc_decode
  import vos_soc_map_pkg::*;
#(
  // The default byte count ranges from 0 to 31.
  parameter int unsigned BytesWidth = 5
) (
  // Physical address width (R-15-002a).
  input  logic [VosPhysAddrBits-1:0]          addr_i,
  // A zero byte count yields no hit.
  input  logic [BytesWidth-1:0]               bytes_i,
  // A load clears both bits. Setting both denies permission.
  input  logic                                fetch_i,
  input  logic                                write_i,

  // Containing region and its index.
  output logic                                region_hit_o,
  output logic [$clog2(VosRegionCount)-1:0]   region_index_o,
  // PMA verdict. Deny when no region contains the access.
  output logic                                permitted_o,
  // Containing aperture and its index.
  output logic                                aperture_hit_o,
  output logic [$clog2(VosApertureCount)-1:0] aperture_index_o,
  // Permitted device access outside the apertures.
  output logic                                unclaimed_io_o
);

  // Widen before adding the byte count. The half-open interval retains an
  // out-of-range end so containment can reject the access.
  logic [63:0] access_lo;
  logic [63:0] access_hi;

  assign access_lo = {{(64 - VosPhysAddrBits) {1'b0}}, addr_i};
  assign access_hi = access_lo + {{(64 - BytesWidth) {1'b0}}, bytes_i};

  // Reject accesses that straddle regions because no single PMA applies.
  always_comb begin
    region_hit_o   = 1'b0;
    region_index_o = '0;
    permitted_o    = 1'b0;
    for (int unsigned i = 0; i < VosRegionCount; i++) begin
      if (bytes_i != '0
          && access_lo >= VosRegions[i].base
          && access_hi <= (VosRegions[i].base + VosRegions[i].size)) begin
        region_hit_o   = 1'b1;
        region_index_o = ($clog2(VosRegionCount))'(i);
        // Fetch needs execute permission. Reject combined fetch and store.
        // [pmaCheck](../model/model/sys/mem.sail#pmaCheck)
        permitted_o    = ~(fetch_i & write_i)
                       & (~fetch_i | VosRegions[i].executable)
                       & (~write_i | VosRegions[i].writable)
                       & (fetch_i | write_i | VosRegions[i].readable);
      end
    end
  end

  always_comb begin
    aperture_hit_o   = 1'b0;
    aperture_index_o = '0;
    for (int unsigned i = 0; i < VosApertureCount; i++) begin
      if (bytes_i != '0
          && access_lo >= VosApertures[i].base
          && access_hi <= (VosApertures[i].base + VosApertures[i].size)) begin
        aperture_hit_o   = 1'b1;
        aperture_index_o = ($clog2(VosApertureCount))'(i);
      end
    end
  end

  // The route needs this flag, the DTB interval (outside every aperture) and
  // the access kind.
  assign unclaimed_io_o = region_hit_o & permitted_o & ~aperture_hit_o
                        & VosRegions[region_index_o].io;

endmodule : vos_soc_decode

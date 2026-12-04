// SPDX-License-Identifier: Apache-2.0
#include "Vq49c_block_protocol.h"
#include "sail_riscv_model.h"
#include <sail_config.h>

#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr uint64_t Initial = 0x0706050403020100;
constexpr uint64_t Staged = 0xf8f9fafbfcfdfeff;
constexpr uint64_t Replacement = 0xdeadbeef01234567;
constexpr uint64_t TearMask = 0x55aa55aa55aa55aa;
constexpr uint64_t Write = 2;

struct Event {
  uint64_t kind, block, payload;
};

struct RegisterOffsets {
  uint64_t version, status, result, block, command, ack, data, hole;
};

void require(bool condition, const std::string &place, const char *reason) {
  if (!condition) {
    throw std::runtime_error(place + ": " + reason);
  }
}

class SailDevice final : public hart::Model {
  bool blkdev_host_persist(uint64_t kind, uint64_t offset, uint64_t length) override {
    require(length == 8 && offset == 0, place, "Sail backend extent");
    events.push_back({kind, zblkdev_pending_block, word(zblkdev_payload)});
    return true;
  }

public:
  std::string place;
  std::vector<Event> events;

  SailDevice() { model_init(); }
  ~SailDevice() { model_fini(); }

  static uint64_t word(const hart::zz5vecz8z5bv8z9 &bytes) {
    require(bytes.len >= 8, "Sail word", "device buffer length");
    uint64_t result = 0;
    for (unsigned i = 0; i < 8; ++i) {
      require(bytes.data[i] <= 255, "Sail word", "invalid byte");
      result |= bytes.data[i] << (8 * i);
    }
    return result;
  }

  void boundary(bool reset, bool step, bool fail, uint64_t mask) {
    // The model's reset and progress inputs consume this view synchronously.
    std::vector<uint64_t> bytes(static_cast<size_t>(zblkdev_max_block_bytes));
    require(bytes.size() >= 8, place, "Sail mask buffer length");
    for (unsigned i = 0; i < 8; ++i) {
      bytes[i] = (mask >> (8 * i)) & 255;
    }
    hart::zz5vecz8z5bv8z9 view{};
    view.len = bytes.size();
    view.data = bytes.data();
    hart::zoptionzIbzK misplaced{};
    misplaced.kind = hart::Kind_zNonezIbzK;
    misplaced.variants.zNonezIbzK = UNIT;
    mpz_t epoch;
    mpz_init_set(epoch, zblkdev_epoch);
    zblkdev_boundary(reset, step, epoch, fail, misplaced, view);
    mpz_clear(epoch);
  }

  uint64_t access(bool write, uint64_t offset, uint64_t data, bool fault) {
    mpz_t at;
    mpz_init_set_ui(at, offset);
    uint64_t value = 0;
    if (write && fault) {
      zblk_test_store_fault(at, data);
    } else if (write) {
      zblk_test_write(at, data);
    } else if (fault) {
      zblk_test_load_fault(at);
    } else {
      value = zblk_test_read(at);
    }
    mpz_clear(at);
    return value;
  }

  void check_crossing(uint64_t address, uint8_t width) {
    hart::zMemoryAccessTypezIEmem_payloadz5zK load{};
    load.kind = hart::Kind_zLoadzIEmem_payloadz5zK;
    load.variants.zLoadzIEmem_payloadz5zK = hart::zData;
    require(zblkdev_claims(address, width), place, "Sail no longer claims the aperture overlap");
    require(!zblkdev_access_valid(load, address, width), place, "Sail accepted a crossing access");
  }
};

class Comparison {
  SailDevice &sail;
  Vq49c_block_protocol rtl;
  const uint64_t base, size, endpoint;
  const RegisterOffsets registers;
  uint64_t media = Initial;
  unsigned samples = 0;

  void label(const char *name) {
    sail.place = name;
    sail.events.clear();
  }

  void records(const char *kind, unsigned backend_kind = 0) {
    uint64_t backend_block = 0;
    uint64_t payload = 0;
    if (backend_kind != 0) {
      backend_block = rtl.block_o;
      payload = rtl.payload_o;
    }
    std::printf("%02u %s %s route=%s endpoint=%u response=%u fault=%u data=%016" PRIx64
                " effect=%u command=%u block=%" PRIu64 " payload=%016" PRIx64 "\n",
                ++samples, sail.place.c_str(), kind,
                !rtl.request_i ? "-" : rtl.route_error_o ? "error" : "aperture",
                rtl.aperture_o && rtl.request_i ? rtl.endpoint_o : 0u,
                static_cast<unsigned>(rtl.response_o), static_cast<unsigned>(rtl.response_o && rtl.fault_o),
                static_cast<uint64_t>(rtl.data_o), backend_kind, backend_kind == 0 ? 0u : rtl.command_o,
                backend_block, payload);
  }

  void tick() {
    rtl.clk_i = 1;
    rtl.eval();
    rtl.clk_i = 0;
    rtl.eval();
  }

  void route(uint64_t address, uint8_t width, bool write, bool contained) {
    rtl.request_i = 1;
    rtl.address_i = address;
    rtl.bytes_i = width;
    rtl.write_i = write;
    rtl.eval();
    require(rtl.aperture_o == contained && rtl.route_error_o != contained && !rtl.dtb_o && !rtl.memory_o,
            sail.place, "RTL route selection");
    if (contained) {
      require(rtl.endpoint_o == endpoint, sail.place, "RTL selected the wrong endpoint");
    }
  }

  uint64_t bus(const char *name, bool write, uint64_t offset, uint64_t data = 0, bool fault = false) {
    label(name);
    rtl.data_i = data;
    route(base + offset, 8, write, true);
    const uint64_t wanted = sail.access(write, offset, data, fault);
    records(write ? "store" : "load");
    require(rtl.response_o && rtl.fault_o == fault && !rtl.tag_o && rtl.data_o == wanted,
            sail.place, "RTL register decision disagrees with Sail");
    require(!rtl.commit_o && !rtl.tear_o && sail.events.empty(), sail.place, "bus access caused backend work");
    tick();
    require(SailDevice::word(sail.zblkdev_medium) == media, sail.place, "bus access changed the medium");
    rtl.request_i = 0;
    rtl.eval();
    return wanted;
  }

  void crossing(const char *name, uint64_t address) {
    label(name);
    route(address, 16, false, false);
    sail.check_crossing(address, 16);
    records("load");
    require(!rtl.response_o && !rtl.commit_o && !rtl.tear_o && sail.events.empty(),
            sail.place, "crossing request reached the wrapper or backend");
    tick();
    rtl.request_i = 0;
    rtl.eval();
  }

  void boundary(const char *name, bool reset, bool step, bool fail, unsigned kind, uint64_t mask = 0) {
    label(name);
    rtl.reset_i = reset;
    rtl.step_i = step;
    rtl.backend_error_i = fail;
    rtl.eval();
    sail.boundary(reset, step, fail, mask);
    const bool commit = kind == 2;
    const bool tear = kind == 4 || kind == 5;
    records(reset ? "reset" : "progress", rtl.commit_o ? 2 : rtl.tear_o ? (reset ? 5 : 4) : 0);
    require(sail.events.size() == (kind != 0), sail.place, "unexpected Sail backend effect count");
    require(rtl.backend_request_o == (kind == 2 || kind == 4) &&
                rtl.commit_o == commit && rtl.tear_o == tear && !rtl.response_o,
            sail.place, "RTL backend event position disagrees with Sail");
    if (kind != 0) {
      const Event &event = sail.events.front();
      require(event.kind == kind && rtl.command_o == Write && rtl.block_o == event.block &&
                rtl.payload_o == event.payload && event.payload == Staged,
              sail.place, "RTL backend command, block or payload disagrees with Sail");
      // Only the RTL pins drive this independent synchronous backing word.
      media = rtl.commit_o ? rtl.payload_o : (media & ~mask) | (rtl.payload_o & mask);
    }
    tick();
    require(SailDevice::word(sail.zblkdev_medium) == media, sail.place, "backing effect disagrees with Sail");
    rtl.reset_i = 0;
    rtl.step_i = 0;
    rtl.backend_error_i = 0;
    rtl.eval();
  }

  void expect_read(const char *name, uint64_t offset, uint64_t value) {
    require(bus(name, false, offset) == value, sail.place, "fixture register value");
  }

  void submit(bool staged) {
    bus("select-block", true, registers.block);
    if (staged) {
      bus("stage-word", true, registers.data, Staged);
    }
    bus("submit-write", true, registers.command, Write);
  }

  void finish(uint64_t status, uint64_t result) {
    expect_read("terminal-status", registers.status, status);
    expect_read("terminal-result", registers.result, result);
    bus("acknowledge", true, registers.ack, 1);
    expect_read("after-ack-status", registers.status, 0);
    expect_read("after-ack-result", registers.result, 0);
  }

public:
  Comparison(SailDevice &device, uint64_t base_, uint64_t size_, uint64_t endpoint_, RegisterOffsets offsets)
      : sail(device), base(base_), size(size_), endpoint(endpoint_), registers(offsets) {
    rtl.clk_i = 0;
    rtl.reset_i = 0;
    rtl.request_i = 0;
    rtl.step_i = 0;
    rtl.backend_error_i = 0;
    rtl.address_i = base;
    rtl.bytes_i = 8;
    rtl.write_i = 0;
    rtl.data_i = 0;
    rtl.eval();
  }

  void run() {
    require(sail.zplat_blkdev_base == base && sail.zplat_blkdev_sizze == size &&
              mpz_cmp_ui(sail.zplat_blkdev_block_bytes, 8) == 0 &&
              mpz_cmp_ui(sail.zplat_blkdev_block_count, 1) == 0 &&
              mpz_cmp_ui(sail.zplat_blkdev_write_steps, 2) == 0 &&
              SailDevice::word(sail.zblkdev_medium) == media,
            "fixture", "unexpected Sail geometry, progress bound or initial backing");
    boundary("initial-reset", true, false, false, 0);
    expect_read("route-first", registers.version, 1);
    bus("route-last", false, size - 8, 0, true);
    bus("route-internal-hole", false, registers.hole, 0, true);
    crossing("route-cross-start", base - 8);
    crossing("route-cross-end", base + size - 8);

    submit(false);
    boundary("unstaged-first-step", false, true, false, 0);
    boundary("unstaged-last-step", false, true, false, 0);
    finish(3, 3);

    submit(true);
    bus("busy-staging-write", true, registers.data, Replacement, true);
    boundary("complete-first-step", false, true, false, 0);
    boundary("complete-last-step", false, true, false, 2);
    finish(2, 0);

    // Restore the identical backing on both sides before a nontrivial tear.
    sail.zblkdev_initializze(UNIT);
    media = Initial;
    submit(true);
    boundary("reset-first-step", false, true, false, 0);
    boundary("reset-wins-last-step", true, true, false, 5, TearMask);
    boundary("after-reset-progress", false, true, false, 0);
    expect_read("after-reset-status", registers.status, 0);
    expect_read("after-reset-result", registers.result, 0);
    require(media == ((Initial & ~TearMask) | (Staged & TearMask)), sail.place, "reset tear value");
    rtl.final();
    std::printf("PASS Q49c %u ordered device and route observations\n", samples);
  }
};
} // namespace

int main(int argc, char **argv) {
  if (argc != 13) {
    std::fputs("usage: q49c_block_protocol CONFIG BASE SIZE ENDPOINT VERSION STATUS RESULT BLOCK COMMAND ACK DATA HOLE\n",
               stderr);
    return EXIT_FAILURE;
  }
  try {
    std::ifstream file(argv[1]);
    require(file.is_open(), "fixture", "cannot open the Sail composition");
    const std::string config(std::istreambuf_iterator<char>{file}, std::istreambuf_iterator<char>{});
    sail_config_set_string(config.c_str());
    const auto number = [&](int index) { return std::stoull(argv[index]); };
    const RegisterOffsets offsets{number(5), number(6), number(7), number(8),
                                  number(9), number(10), number(11), number(12)};
    SailDevice sail;
    sail.zblkdev_initializze(UNIT);
    Comparison(sail, number(2), number(3), number(4), offsets).run();
    return EXIT_SUCCESS;
  } catch (const std::exception &error) {
    std::fprintf(stderr, "FAIL Q49c %s\n", error.what());
    return EXIT_FAILURE;
  }
}

// SPDX-License-Identifier: Apache-2.0
#include "Vvos_block_device.h"
#include "vos_block_image.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <numeric>
#include <string>
#include <string_view>

namespace {
constexpr size_t BlockBytes = 64, BlockCount = 2;
constexpr blkdev::geometry Geometry{BlockBytes, BlockCount};
// Independent expectations from the [version-1 PIO ABI](../../interfaces/block-device-contract.md#register-layout).
constexpr uint64_t Status = 0x18, Result = 0x20, Block = 0x28, Command = 0x30, Ack = 0x38, Data = 0x100;
constexpr unsigned Read = 1, Write = 2, Flush = 3, Busy = 1, Done = 2, Error = 3, Io = 4;
constexpr const char *Magic = "VOSBLK01";
const Vvos_block_device *observed = nullptr;
unsigned sync_calls = 0;
bool sync_failed = false, sync_outside_boundary = false;

void check(bool good, const char *message) {
  if (!good) {
    throw std::runtime_error(message);
  }
}

std::vector<uint8_t> fixture() {
  std::vector<uint8_t> bytes(BlockCount * BlockBytes);
  std::iota(bytes.begin(), bytes.end(), 0);
  return bytes;
}

std::array<uint8_t, BlockBytes> payload() {
  std::array<uint8_t, BlockBytes> bytes;
  for (size_t i = 0; i < bytes.size(); ++i) {
    bytes[i] = static_cast<uint8_t>(239 - 3 * i);
  }
  return bytes;
}

uint64_t word(std::span<const uint8_t> bytes, size_t offset) {
  uint64_t result = 0;
  for (size_t i = 0; i < 8; ++i) {
    result |= uint64_t{bytes[offset + i]} << (8 * i);
  }
  return result;
}

void check_raw(const std::filesystem::path &path, std::span<const uint8_t> expected) {
  std::ifstream file(path, std::ios::binary);
  const std::vector<uint8_t> raw((std::istreambuf_iterator<char>(file)), {});
  check(raw.size() == 32 + expected.size(), "raw image length");
  check(std::equal(Magic, Magic + 8, raw.begin()), "raw image magic");
  check(word(raw, 8) == BlockBytes && word(raw, 16) == BlockCount && word(raw, 24) == 0, "raw geometry");
  check(std::equal(expected.begin(), expected.end(), raw.begin() + 32), "raw medium differs");
}

void expect_start_refusal(const std::filesystem::path &path, blkdev::geometry geometry, std::string_view reason) {
  try {
    blkdev::image image(path.string(), blkdev::image::mode::open, geometry, {});
  } catch (const blkdev::refusal &error) {
    check(std::string_view(error.what()).find(reason) != std::string_view::npos, "wrong startup refusal");
    return;
  }
  throw std::runtime_error("startup should refuse this image");
}

class bench {
public:
  bench(const std::filesystem::path &path, std::string_view run)
      : image(path.string(), blkdev::image::mode::open, Geometry, {},
              (path.parent_path() / (std::string(run) + ".jsonl")).string()), adapter(rtl, image) {
    rtl.clk_i = 0;
    rtl.req_valid_i = 0;
    rtl.req_ordinary_i = 1;
    rtl.req_bytes_i = 8;
    adapter.advance(true, false);
  }

  uint64_t bus(uint64_t register_offset, bool write = false, uint64_t value = 0, bool error = false) {
    rtl.req_valid_i = 1;
    rtl.req_write_i = write;
    rtl.req_offset_i = register_offset;
    rtl.req_data_i = value;
    rtl.eval();
    check(rtl.rsp_valid_o && !rtl.rsp_tag_o && rtl.rsp_error_o == error, "PIO response, clear tag or refusal");
    const uint64_t result = rtl.rsp_data_o;
    adapter.advance(false, false);
    rtl.req_valid_i = 0;
    return result;
  }

  void stage(std::span<const uint8_t> bytes) {
    bus(Block, true, 1);
    for (size_t i = bytes.size(); i != 0; i -= 8) {
      bus(Data + i - 8, true, word(bytes, i - 8));
    }
    bus(Command, true, Write);
  }

  void step(const vos::block_boundary &fault = {}) { adapter.advance(false, true, fault); }

  void result(uint64_t status, uint64_t value) {
    check(bus(Status) == status && bus(Result) == value, "terminal status or result");
  }

  void close() {
    check(image.close(), "image close refused the persistence receipt");
    rtl.final();
  }

  Vvos_block_device rtl;
  blkdev::image image;
  vos::block_image_adapter<Vvos_block_device> adapter;
};
} // namespace

extern "C" int __real_fdatasync(int fd);
extern "C" int __wrap_fdatasync(int fd) {
  ++sync_calls;
  if (observed && (observed->clk_i || (!observed->backend_request_o && !observed->backend_tear_o))) {
    sync_outside_boundary = true;
  }
  if (sync_failed) {
    errno = EIO;
    return -1;
  }
  return __real_fdatasync(fd);
}

int main(int argc, char **argv) {
  try {
    check(argc == 2, "usage: vos-block-image-check WORK_DIRECTORY");
    const auto path = std::filesystem::path(argv[1]) / "device.img";
    expect_start_refusal(path, Geometry, "cannot open image");
    auto expected = fixture();
    {
      blkdev::image image(path.string(), blkdev::image::mode::create, Geometry, expected);
      check(image.close(), "fixture image close");
    }
    expect_start_refusal(path, {2 * BlockBytes, 1}, "records geometry");
    check_raw(path, expected);

    const auto incoming = payload();
    {
      bench device(path, "write");
      observed = &device.rtl;
      expect_start_refusal(path, Geometry, "held by another run");
      device.stage(incoming);
      device.step();
      device.result(Busy, 0);
      check(sync_calls == 0, "nonfinal step called durability barrier");
      check_raw(path, expected);
      device.step();
      check(sync_calls == 1 && !sync_outside_boundary, "write did not sync once before final clock edge");
      std::ranges::copy(incoming, expected.begin() + BlockBytes);
      check_raw(path, expected);
      device.result(Done, 0);
      device.bus(Ack, true, 1);
      device.bus(Block, true, UINT64_MAX);
      device.bus(Command, true, Flush);
      device.step();
      device.result(Done, 0);
      check(sync_calls == 2 && !sync_outside_boundary, "flush did not sync before DONE");
      device.close();
      observed = nullptr;
    }
    {
      bench device(path, "reopen");
      observed = &device.rtl;
      device.result(0, 0);
      device.bus(Block, true, 1);
      device.bus(Command, true, Read);
      device.step();
      device.step();
      device.result(Done, 0);
      for (size_t i = 0; i < BlockBytes; i += 8) {
        check(device.bus(Data + i) == word(incoming, i), "reopened read returned the wrong block");
      }
      device.bus(Ack, true, 1);
      device.bus(Command, true, Read);
      device.step();
      device.step({.misplaced_read = 1});
      device.result(Done, 0);
      check(device.bus(Data) == word(incoming, 0), "explicit misplaced read lost the configured bytes");
      device.bus(Ack, true, 1);
      device.bus(Command, true, Read);
      device.step();
      device.step({.fail = true});
      device.result(Error, Io);
      device.bus(Data, false, 0, true);
      device.bus(Ack, true, 1);

      const std::vector<uint8_t> original = fixture();
      const std::span<const uint8_t> old_source(original.data(), BlockBytes);
      std::array<uint8_t, BlockBytes> mask{};
      for (size_t i = 0; i < BlockBytes; ++i) {
        mask[i] = i % 2 == 0 ? 0xa5 : 0x42;
      }
      device.stage(old_source);
      device.step();
      device.step({.fail = true, .tear_mask = mask});
      device.result(Error, Io);
      for (size_t i = 0; i < BlockBytes; ++i) {
        expected[BlockBytes + i] = (incoming[i] & ~mask[i]) | (old_source[i] & mask[i]);
      }
      check_raw(path, expected);
      device.bus(Ack, true, 1);

      device.stage(incoming);
      device.step();
      observed = nullptr;
      expected.back() = 0x57;
      check(device.image.persist_bytes(static_cast<uint64_t>(blkdev::event::media_fault),
                                       expected.size() - 1, 1, expected.data(), expected.size()),
            "explicit media fault was not persisted");
      observed = &device.rtl;
      device.adapter.advance(true, true, {.tear_mask = mask});
      for (size_t i = 0; i < BlockBytes; ++i) {
        expected[BlockBytes + i] = (expected[BlockBytes + i] & ~mask[i]) | (incoming[i] & mask[i]);
      }
      check_raw(path, expected);
      device.step();
      device.result(0, 0);
      check(sync_calls == 5 && !sync_outside_boundary, "media fault and reset did not sync at distinct boundaries");

      device.bus(Block, true, UINT64_MAX);
      device.bus(Command, true, Flush);
      sync_failed = true;
      device.step();
      sync_failed = false;
      device.result(Error, Io);
      check(sync_calls == 6 && !device.image.healthy() && !sync_outside_boundary, "sync failure was not sticky");
      device.bus(Ack, true, 1);
      device.bus(Command, true, Read);
      device.step();
      device.step();
      device.result(Error, Io);
      check(sync_calls == 6, "a failed image executed another durability barrier");
      device.close();
      observed = nullptr;
    }
    check_raw(path, expected);
    {
      bench device(path, "reset-failure");
      observed = &device.rtl;
      device.stage(incoming);
      device.step();
      std::array<uint8_t, BlockBytes> mask{};
      sync_failed = true;
      bool refused = false;
      try {
        device.adapter.advance(true, true, {.tear_mask = mask});
      } catch (const std::runtime_error &error) {
        refused = std::string_view(error.what()) == "block reset tear could not be persisted";
      }
      sync_failed = false;
      check(refused && !device.rtl.clk_i && sync_calls == 7 && !sync_outside_boundary,
            "failed reset tear did not stop before advancing the clock");
      device.close();
      observed = nullptr;
    }
    check_raw(path, expected);
    std::cout << "PASS RTL block image write-through, reopen, geometry/lock refusals, reset tear and sticky IO\n";
    return 0;
  } catch (const std::exception &error) {
    std::cerr << "FAIL RTL block image: " << error.what() << '\n';
    return 1;
  }
}

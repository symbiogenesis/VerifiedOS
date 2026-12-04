// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "blkdev_image.h"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <type_traits>
#include <vector>

namespace vos {

struct block_boundary {
  bool fail = false;
  std::span<const uint8_t> tear_mask{};
  std::optional<uint64_t> misplaced_read{};
};

// Connects the synchronous block-device pins to the existing host image.
template <class Device>
class block_image_adapter {
public:
  block_image_adapter(Device &device, blkdev::image &image)
      : device_(device), image_(image), scratch_(image.current_bytes().size()) {
    if (image_.shape().block_bytes != sizeof(device_.backend_payload_o) ||
        image_.shape().block_bytes != sizeof(device_.backend_read_i)) {
      throw std::invalid_argument("block image width does not match the Verilated device");
    }
  }

  void advance(bool reset, bool step, const block_boundary &fault = {}) {
    if (device_.clk_i) {
      throw std::logic_error("block backend boundary requires a low clock");
    }
    device_.reset_i = reset;
    device_.step_i = step;
    device_.backend_error_i = false;
    device_.eval();

    if (reset && device_.backend_tear_o) {
      if (fault.fail || fault.misplaced_read) {
        throw std::invalid_argument("reset write tear received a completion fault");
      }
      if (!write(blkdev::event::reset_tear, fault.tear_mask)) {
        throw std::runtime_error("block reset tear could not be persisted");
      }
    } else if (device_.backend_request_o) {
      device_.backend_error_i = !complete(fault);
    } else if (fault.fail || !fault.tear_mask.empty() || fault.misplaced_read) {
      throw std::invalid_argument("block fault supplied without a matching backend boundary");
    }

    device_.eval();
    device_.clk_i = true;
    device_.eval();
    device_.clk_i = false;
    device_.reset_i = false;
    device_.step_i = false;
    device_.backend_error_i = false;
    device_.eval();
  }

private:
  static uint8_t payload_byte(const auto &pin, size_t i) {
    if constexpr (std::is_integral_v<std::remove_cvref_t<decltype(pin)>>) {
      return static_cast<uint8_t>(pin >> (8 * i));
    } else {
      return static_cast<uint8_t>(pin[i / 4] >> (8 * (i % 4)));
    }
  }

  static void put_byte(auto &pin, size_t i, uint8_t byte) {
    if constexpr (std::is_integral_v<std::remove_cvref_t<decltype(pin)>>) {
      if (i == 0) {
        pin = 0;
      }
      pin |= uint64_t{byte} << (8 * i);
    } else {
      if (i % 4 == 0) {
        pin[i / 4] = 0;
      }
      pin[i / 4] |= uint32_t{byte} << (8 * (i % 4));
    }
  }

  size_t block_offset(uint64_t block) const {
    if (block >= image_.shape().block_count) {
      throw std::invalid_argument("block backend request is outside the host image");
    }
    return static_cast<size_t>(block * image_.shape().block_bytes);
  }

  bool write(blkdev::event kind, std::span<const uint8_t> mask) {
    const size_t width = image_.shape().block_bytes;
    if (kind != blkdev::event::write && mask.size() != width) {
      throw std::invalid_argument("block write tear requires one complete mask");
    }
    const size_t offset = block_offset(device_.backend_block_o);
    const auto &previous = image_.current_bytes();
    for (size_t i = 0; i < width; ++i) {
      const auto incoming = payload_byte(device_.backend_payload_o, i);
      scratch_[offset + i] = mask.empty() ? incoming
          : (previous[offset + i] & ~mask[i]) | (incoming & mask[i]);
    }
    return image_.persist_bytes(static_cast<uint64_t>(kind), offset, width, scratch_.data(), scratch_.size());
  }

  bool complete(const block_boundary &fault) {
    const auto command = static_cast<blkdev::event>(device_.backend_command_o);
    if ((fault.misplaced_read && (command != blkdev::event::read || fault.fail)) ||
        (!fault.tear_mask.empty() && (command != blkdev::event::write || !fault.fail))) {
      throw std::invalid_argument("block fault does not match the pending command");
    }
    if (!image_.healthy()) {
      return false;
    }
    if (fault.fail) {
      if (command == blkdev::event::write) {
        write(blkdev::event::write_error_tear, fault.tear_mask);
      }
      return false;
    }
    if (command == blkdev::event::write) {
      return write(command, {});
    }
    if (command != blkdev::event::read && command != blkdev::event::flush) {
      throw std::invalid_argument("unknown block backend command");
    }
    const size_t offset = command == blkdev::event::read
        ? block_offset(fault.misplaced_read.value_or(device_.backend_block_o)) : 0;
    if (!image_.persist_bytes(static_cast<uint64_t>(command), 0, 0, nullptr, 0)) {
      return false;
    }
    if (command == blkdev::event::read) {
      for (size_t i = 0; i < image_.shape().block_bytes; ++i) {
        put_byte(device_.backend_read_i, i, image_.current_bytes()[offset + i]);
      }
    }
    return true;
  }

  Device &device_;
  blkdev::image &image_;
  std::vector<uint8_t> scratch_;
};

} // namespace vos

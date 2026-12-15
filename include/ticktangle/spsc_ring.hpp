#pragma once

#include <atomic>
#include <bit>
#include <cstddef>
#include <stdexcept>
#include <vector>

namespace ticktangle {

// One dispatcher calls try_push and one worker calls try_pop. Construct the
// ring before either starts and keep it alive until both have stopped.
class SpscRing {
public:
    explicit SpscRing(std::size_t capacity) : slots_(checked_capacity(capacity)) {}

    [[nodiscard]] std::size_t capacity() const noexcept { return slots_.size(); }

    // A full ring leaves every published job available to drain.
    [[nodiscard]] bool try_push(std::size_t job_index) noexcept {
        const auto write = write_.position.load(std::memory_order_relaxed);
        const auto read = read_.position.load(std::memory_order_acquire);
        if (write - read == capacity()) {
            return false;
        }
        slots_[write & (capacity() - 1)] = job_index;
        write_.position.store(write + 1, std::memory_order_release);
        return true;
    }

    // An empty ring leaves job_index untouched.
    [[nodiscard]] bool try_pop(std::size_t& job_index) noexcept {
        const auto read = read_.position.load(std::memory_order_relaxed);
        const auto write = write_.position.load(std::memory_order_acquire);
        if (read == write) {
            return false;
        }
        job_index = slots_[read & (capacity() - 1)];
        read_.position.store(read + 1, std::memory_order_release);
        return true;
    }

private:
    static std::size_t checked_capacity(std::size_t capacity) {
        if (!std::has_single_bit(capacity)) {
            throw std::invalid_argument("SPSC ring capacity must be a positive power of two");
        }
        return capacity;
    }

    // The live distance is at most capacity, strictly below the unsigned
    // modulus. Unsigned subtraction and power-of-two indexing survive wrap.
    // Each cursor starts on its own 128-byte boundary.
    struct alignas(128) Cursor {
        std::atomic<std::size_t> position{0};
    };

    std::vector<std::size_t> slots_;
    Cursor write_;
    Cursor read_;
};

} // namespace ticktangle

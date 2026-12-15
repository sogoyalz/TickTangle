#include "ticktangle/spsc_ring.hpp"

#include <array>
#include <iostream>
#include <stdexcept>
#include <thread>

namespace {

using ticktangle::SpscRing;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void check_capacity_validation() {
    for (const std::size_t capacity : {0, 3, 6}) {
        try {
            SpscRing ring(capacity);
        } catch (const std::invalid_argument&) {
            continue;
        }
        throw std::logic_error("invalid ring capacity accepted");
    }
}

void check_boundaries() {
    SpscRing ring(2);
    std::size_t job = 99;
    require(ring.capacity() == 2, "ring lost a waiting slot");
    require(!ring.try_pop(job) && job == 99, "empty pop changed the output");
    require(ring.try_push(0) && ring.try_push(1), "ring rejected a job before reaching capacity");
    require(!ring.try_push(2), "full ring accepted a third job");
    require(ring.try_pop(job) && job == 0, "full push overwrote the oldest job");
    require(ring.try_pop(job) && job == 1, "full push changed the published prefix");
    require(!ring.try_pop(job) && job == 1, "drain returned an unpublished job");

    require(ring.try_push(3) && ring.try_push(4), "drained ring did not reuse both slots");
    for (std::size_t next = 5; next < 10'000; ++next) {
        require(ring.try_pop(job) && job == next - 2, "slot wrap broke FIFO order");
        require(ring.try_push(next), "ring could not reuse a slot across wrap");
        require(!ring.try_push(next + 1), "wrapped ring exceeded capacity");
    }
    require(ring.try_pop(job) && job == 9'998, "wrapped ring lost the penultimate job");
    require(ring.try_pop(job) && job == 9'999, "wrapped ring lost the final job");
    require(!ring.try_pop(job), "wrapped ring failed to drain");
}

void check_concurrent_transfer(std::size_t capacity) {
    SpscRing ring(capacity);
    constexpr std::size_t job_count = 200'000;
    const std::jthread producer([&] {
        for (std::size_t job = 0; job < job_count; ++job) {
            if (job % 113 == 0) {
                std::this_thread::yield();
            }
            while (!ring.try_push(job)) {
                std::this_thread::yield();
            }
        }
    });

    bool ordered = true;
    std::size_t job = 0;
    for (std::size_t expected = 0; expected < job_count; ++expected) {
        if (expected % 127 == 0) {
            std::this_thread::yield();
        }
        while (!ring.try_pop(job)) {
            std::this_thread::yield();
        }
        ordered &= job == expected;
    }
    require(ordered, "concurrent transfer changed job order or contents");
    require(!ring.try_pop(job), "concurrent transfer left an extra job");
}

} // namespace

int main() {
    try {
        check_capacity_validation();
        check_boundaries();
        for (const auto capacity : std::array<std::size_t, 3>{1, 2, 64}) {
            check_concurrent_transfer(capacity);
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

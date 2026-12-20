#include "ticktangle/measurement_clock.hpp"
// One synthetic, unpaced trial per process. No input file is accepted.
#include "ticktangle/paced_replay.hpp"

#include <bit>
#include <charconv>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string_view>
#if defined(__APPLE__) || defined(__linux__)
#include <sys/resource.h>
#endif

namespace {
using namespace ticktangle;

std::size_t number(std::string_view text) {
    std::size_t result{};
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, result);
    if (parsed.ec != std::errc{} || parsed.ptr != end) {
        throw std::invalid_argument("expected an unsigned integer");
    }
    return result;
}

std::uint64_t peak_bytes() {
#if defined(__APPLE__) || defined(__linux__)
    rusage info{};
    if (getrusage(RUSAGE_SELF, &info) != 0 || info.ru_maxrss <= 0) {
        throw std::runtime_error("peak memory unavailable");
    }
#ifdef __APPLE__
    return static_cast<std::uint64_t>(info.ru_maxrss);
#else
    return static_cast<std::uint64_t>(info.ru_maxrss) * 1024;
#endif
#else
    return 0; // Reported as unavailable.
#endif
}

InitializedReplayWindow fixture(std::size_t jobs, std::size_t symbols) {
    InitializedReplayWindow w;
    w.first_measured_job = 0;
    w.backlog_at_measurement.resize(2);
    w.jobs.reserve(jobs);
    for (std::uint16_t loc = 1; loc <= symbols; ++loc) {
        auto& book = w.initial_books.try_emplace(loc, loc).first->second;
        book.apply({{'A',loc,0,0},AddOrder{1,OrderSide::buy,10,{},100,{}}});
        book.apply({{'A',loc,0,0},AddOrder{2,OrderSide::sell,10,{},110,{}}});
    }
    for (std::size_t i = 0; i < jobs; ++i) {
        const auto loc = static_cast<std::uint16_t>(i % symbols + 1);
        const auto id = i / (2 * symbols) + 3;
        // Deliberate ordinal gaps. The ordinal shift distributes the 1-in-16
        // sample across workers instead of locking to one lane.
        const auto ordinal = i + 1 + i / 31;
        if (i % (2 * symbols) < symbols) {
            w.jobs.push_back({ordinal,0,i % 2,{{'A',loc,0,0},AddOrder{id,OrderSide::buy,10,{},101,{}}}});
        } else {
            w.jobs.push_back({ordinal,0,i % 2,{{'D',loc,0,0},DeleteOrder{id}}});
        }
    }
    return w;
}
} // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 4 && argc != 5) throw std::invalid_argument("expected job count, stride, null flag and optional symbol count");
        const auto jobs = number(argv[1]), stride = number(argv[2]), empty = number(argv[3]);
        const auto symbols = argc == 5 ? number(argv[4]) : 4;
        // Even counts preserve worker ownership across add/delete cycles.
        if (symbols < 2 || symbols > 65534 || symbols % 2 || jobs % (2 * symbols)) {
            throw std::invalid_argument("expected complete cycles of an even symbol count");
        }
        if (jobs < 8 || jobs > 1'048'576 || jobs % 8 || (stride != 0 && stride != 1 && stride != 16) || empty > 1) {
            throw std::invalid_argument("invalid trial parameters");
        }
        using namespace std::chrono;
        const auto window = fixture(jobs, symbols);
        ReplayProfile p;
        const auto start = ticktangle::MeasurementClock::now();
        const auto r = run_paced_replay(window, std::bit_ceil(jobs / 2), jobs,
                                        {stride,false,empty != 0}, &p);
        const auto wall = duration_cast<nanoseconds>(ticktangle::MeasurementClock::now() - start).count();
        const auto peak = peak_bytes();
        if (!r.valid() || r.completed_jobs != jobs || !r.elapsed_ns || r.elapsed_ns > p.run_and_join_ns) {
            throw std::runtime_error("invalid replay or clock");
        }
        for (const auto& [loc, book] : window.initial_books) {
            const auto& after = r.final_books.at(loc);
            if (after.orders() != book.orders() || after.bids() != book.bids() || after.asks() != book.asks()) {
                throw std::runtime_error("unexpected terminal state");
            }
        }
        std::cout << "{\"jobs\":" << jobs << ",\"stride\":" << stride << ",\"null\":" << empty
                  << ",\"probes\":" << r.attempts.size() << ",\"wall_ns\":" << wall
                  << ",\"setup_ns\":" << p.setup_ns << ",\"lead_ns\":" << p.lead_ns
                  << ",\"run_and_join_ns\":" << p.run_and_join_ns << ",\"drain_ns\":" << r.elapsed_ns
                  << ",\"collect_ns\":" << p.collect_ns << ",\"audit_ns\":" << p.audit_ns
                  << ",\"lookup_bytes\":" << p.lookup_bytes << ",\"index_bytes\":" << p.sampled_index_bytes
                  << ",\"worker_bytes\":" << p.worker_probe_bytes << ",\"output_bytes\":" << p.output_bytes
                  << ",\"peak_bytes\":";
        if (peak) std::cout << peak;
        else std::cout << "null";
        if (argc == 5) std::cout << ",\"symbols\":" << symbols;
        std::cout << "}\n" << std::flush;
        if (!std::cout) throw std::runtime_error("failed profile write");
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

#pragma once

#include "replay_scratch.hpp"
#include "ticktangle/fifo_clock.hpp"
#include "ticktangle/lifetime_scores.hpp"

#include <array>
#include <map>
#include <numeric>
#include <vector>

struct ReplayJobRow {
    ticktangle::ReplayJob job;
    std::uint64_t start_ns;
    std::uint64_t isolated_start_ns;
    std::uint64_t busy_begin;
};

struct ReplayVersionRow {
    ticktangle::QuoteVersion version;
    ticktangle::QuoteTiming timing;
};

class ReplayHistory {
public:
    static constexpr std::size_t block_rows = 32;

    ReplayHistory(std::size_t workers, std::uint64_t cost)
        : cost_ns(cost), workers_(workers), instruments_(65'536) {}

    const std::uint64_t cost_ns;
    std::size_t censored = 0;
    std::array<std::size_t, 3> outcomes{};

    void assign(std::uint16_t locate, std::size_t owner) { instruments_[locate].owner = owner; }

    [[nodiscard]] std::size_t owner(std::uint16_t locate) const { return instruments_[locate].owner; }
    [[nodiscard]] std::uint64_t job_count() const { return jobs_.size(); }
    [[nodiscard]] std::size_t eligible() const { return std::accumulate(outcomes.begin(), outcomes.end(), std::size_t{0}); }

    ticktangle::QuoteTiming add_job(const ticktangle::ReplayJob& job) {
        auto& instrument = instruments_[job.stock_locate];
        auto& worker = workers_[instrument.owner];
        const auto index = jobs_.size();
        const auto start = std::max(job.arrival_ns, worker.ready);
        const auto own_start = std::max(job.arrival_ns, instrument.ready);
        if (worker.ready <= job.arrival_ns) {
            worker.busy_begin = index;
        }
        worker.ready = ticktangle::checked_fifo_finish(start, cost_ns);
        instrument.ready = ticktangle::checked_fifo_finish(own_start, cost_ns);
        jobs_.append(ReplayJobRow{job, start, own_start, worker.busy_begin});
        return {index, worker.ready, instrument.ready};
    }

    void add_version(std::uint16_t locate, const ticktangle::QuoteVersion& version, ticktangle::QuoteTiming timing) {
        if (version.successor) {
            ++outcomes[static_cast<std::size_t>(ticktangle::classify_lifetime(
                timing.finish_ns, timing.isolated_finish_ns, version.successor->time_ns))];
        } else {
            ++censored;
        }

        auto& stream = instruments_[locate];
        stream.tail.push_back({version, timing});
        if (stream.tail.size() == block_rows) {
            // Link each instrument's blocks on disk. Receipt order is by locate
            // and barrier ordinal, although finalization interleaves instruments.
            const auto block = links_.size();
            versions_.append(stream.tail);
            links_.append(no_block);
            if (stream.last_block == no_block) {
                stream.first_block = block;
            } else {
                links_.overwrite(stream.last_block, block);
            }
            stream.last_block = block;
            stream.tail.clear();
        }
    }

    void flush() {
        jobs_.flush();
        versions_.flush();
        links_.flush();
    }

    template <typename Sink>
    void for_each_version(std::uint16_t locate, Sink emit) {
        const auto& stream = instruments_[locate];
        std::array<ReplayVersionRow, block_rows> rows;
        for (auto block = stream.first_block; block != no_block; block = links_.at(block)) {
            versions_.read(block * block_rows, rows);
            for (const auto& row : rows) {
                emit(row);
            }
        }
        for (const auto& row : stream.tail) {
            emit(row);
        }
    }

    [[nodiscard]] ReplayJobRow job_at(std::uint64_t index) { return jobs_.at(index); }

    template <typename Sink>
    void for_each_job(std::uint64_t begin, std::uint64_t end, Sink emit) {
        std::array<ReplayJobRow, 1'024> rows;
        while (begin < end) {
            auto chunk = std::span(rows).first(static_cast<std::size_t>(std::min<std::uint64_t>(rows.size(), end - begin)));
            jobs_.read(begin, chunk);
            for (const auto& row : chunk) {
                emit(row);
            }
            begin += chunk.size();
        }
    }

private:
    static constexpr auto no_block = std::numeric_limits<std::uint64_t>::max();

    struct WorkerClock {
        std::uint64_t ready = 0;
        std::uint64_t busy_begin = 0;
    };

    struct Instrument {
        std::size_t owner = 0;
        std::uint64_t ready = 0;
        std::uint64_t first_block = no_block;
        std::uint64_t last_block = no_block;
        std::vector<ReplayVersionRow> tail;
    };

    std::vector<WorkerClock> workers_;
    std::vector<Instrument> instruments_;
    ScratchLog<ReplayJobRow> jobs_;
    ScratchLog<ReplayVersionRow> versions_;
    ScratchLog<std::uint64_t> links_;
};

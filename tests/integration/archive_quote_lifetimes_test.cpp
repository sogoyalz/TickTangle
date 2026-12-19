#include "ticktangle/lifetime_scores.hpp"
#include "ticktangle/native_replay_window.hpp"
#include "ticktangle/paced_replay.hpp"
#include "ticktangle/session_inventory.hpp"

#include "../support/gzip_fixture.hpp"

#include <array>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {

using namespace ticktangle;
using ticktangle::test::gzip;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::logic_error(message);
    }
}

void append_integer(std::string& bytes, std::uint64_t value, unsigned width) {
    for (unsigned remaining = width; remaining > 0; --remaining) {
        bytes.push_back(static_cast<char>((value >> ((remaining - 1) * 8)) & 0xff));
    }
}

struct ArchiveFixture {
    std::string wire;
    std::uint64_t ordinal = 0;

    std::uint64_t frame(char type, std::uint16_t locate, std::uint64_t time, std::string_view data) {
        append_integer(wire, 11 + data.size(), 2);
        wire.push_back(type);
        append_integer(wire, locate, 2);
        append_integer(wire, 0, 2);
        append_integer(wire, time, 6);
        wire.append(data);
        return ++ordinal;
    }

    void event(std::uint64_t time, char code) {
        frame('S', 0, time, std::string(1, code));
    }

    static std::string symbol(std::uint16_t locate) { return locate == 1 ? "AAPL    " : "MSFT    "; }

    void directory(std::uint16_t locate) {
        frame('R', locate, 1, symbol(locate) + std::string(20, '\0'));
    }

    void status(std::uint64_t time, std::uint16_t locate, char state) {
        frame('H', locate, time, symbol(locate) + state + "     ");
    }

    std::uint64_t add(std::uint64_t time, std::uint16_t locate, std::uint64_t id,
                      char side, std::uint32_t price) {
        std::string data;
        append_integer(data, id, 8);
        data.push_back(side);
        append_integer(data, 10, 4);
        data += symbol(locate);
        append_integer(data, price, 4);
        return frame('A', locate, time, data);
    }
};

ArchiveQuoteLifetimes derive(const std::string& compressed) {
    std::istringstream stream(compressed, std::ios::binary);
    return derive_archive_quote_lifetimes(stream);
}

template <typename Exception>
void require_rejected(const std::string& compressed) {
    try {
        (void)derive(compressed);
    } catch (const Exception&) {
        return;
    }
    throw std::logic_error("invalid archive returned a quote table");
}

void verify_scorer_rejection() {
    ArchiveQuoteLifetimes archive{};
    archive.jobs = {{1, 0, 1, 'A'}, {2, 0, 2, 'A'}, {3, 1, 1, 'A'}};
    const std::vector<JobTiming> shared{{archive.jobs[0], 0, 0, 5}, {archive.jobs[1], 1, 0, 5},
                                        {archive.jobs[2], 0, 5, 10}};
    auto isolated = shared;
    for (auto& row : isolated) {
        row.worker = row.job.stock_locate;
    }
    (void)score_lifetimes(archive, shared, isolated);
    const auto reject = [&](auto rows, auto own) {
        try {
            (void)score_lifetimes(archive, rows, own);
        } catch (const std::invalid_argument&) {
            return;
        }
        throw std::logic_error("invalid external timing accepted");
    };
    auto bad = shared;
    bad[2].start_ns = 1;
    bad[2].finish_ns = 6;
    auto overlapping = isolated;
    overlapping[2] = bad[2];
    overlapping[2].worker = 1;
    reject(bad, overlapping);
    reject(shared, overlapping);
    bad = shared;
    bad[2].worker = 1;
    reject(bad, isolated);
    bad = shared;
    bad[2].finish_ns = 11;
    reject(bad, isolated);
    bad[2].finish_ns = 0;
    reject(bad, isolated);
    bad[2] = bad[1];
    reject(bad, isolated);
    bad.pop_back();
    reject(bad, isolated);
    bad = shared;
    bad[1].worker = 0;
    reject(bad, isolated);
    auto wrong_own = isolated;
    wrong_own[1].worker = 1;
    reject(shared, wrong_own);
    wrong_own = isolated;
    wrong_own[2].finish_ns = 11;
    reject(shared, wrong_own);
    const auto original = archive.jobs;
    auto invalid_job = [&](ReplayJob modified) {
        archive.jobs[0] = modified;
        auto both = shared;
        auto own = isolated;
        both[0].job = own[0].job = modified;
        reject(both, own);
        archive.jobs = original;
    };
    invalid_job({0, 0, 1, 'A'});
    invalid_job({2, 0, 1, 'A'});
    invalid_job({1, 0, 0, 'A'});
    invalid_job({1, 0, 1, 'Q'});
    auto reversed = shared;
    wrong_own = isolated;
    archive.jobs[2].arrival_ns = 0;
    archive.jobs[1].arrival_ns = 1;
    for (auto* rows : {&reversed, &wrong_own}) {
        (*rows)[1].job = archive.jobs[1];
        (*rows)[1].start_ns = 1;
        (*rows)[2].job = archive.jobs[2];
    }
    reject(reversed, wrong_own);
    constexpr auto last = std::numeric_limits<std::uint64_t>::max();
    archive.jobs = {{1, last-1, 1, 'A'}};
    std::vector<JobTiming> boundary{{archive.jobs.front(), 1, last-1, last}};
    (void)score_lifetimes(archive, boundary, boundary);
    boundary[0].finish_ns = 0;
    reject(boundary, boundary);
}

void verify_complete_archive() {
    ArchiveFixture fixture;
    fixture.event(0, 'O');
    fixture.directory(2);
    fixture.directory(1);
    fixture.status(1, 1, 'T');
    fixture.status(1, 2, 'T');
    fixture.add(2, 1, 1, 'B', 99);
    fixture.add(2, 1, 2, 'S', 115);
    fixture.event(3, 'Q');
    fixture.add(3, 1, 3, 'B', 100);
    fixture.add(3, 2, 1, 'B', 200);
    fixture.add(3, 2, 2, 'S', 220);
    fixture.add(4, 1, 4, 'B', 101);
    const auto other_barrier = fixture.add(4, 2, 3, 'B', 201);
    fixture.add(4, 1, 5, 'B', 102);
    const auto barrier = fixture.add(4, 1, 6, 'B', 95);
    const auto successor = fixture.add(6, 1, 7, 'B', 103);
    fixture.add(6, 2, 4, 'B', 202);
    fixture.add(7, 1, 8, 'B', 104);
    fixture.status(7, 1, 'H'); // Discards the unfinalized group at the tied time.
    fixture.add(8, 1, 9, 'B', 105);
    fixture.status(9, 1, 'T');
    fixture.add(10, 1, 10, 'B', 106);
    fixture.add(11, 1, 11, 'B', 107);
    fixture.frame('Q', 1, 12, std::string(8, '\0') + fixture.symbol(1) + std::string(12, '\0') + 'O');
    fixture.add(13, 1, 12, 'B', 108);
    fixture.add(14, 1, 13, 'B', 109);
    fixture.event(15, 'M');
    fixture.event(16, 'C');

    auto archive = gzip(fixture.wire);
    const auto result = derive(archive);
    require(result.inventory.total_messages == fixture.ordinal &&
                result.inventory.registered_instruments == 2 &&
                result.inventory.displayed_deltas == 17 && result.instruments.size() == 2,
            "archive inventory or instrument count mismatch");
    const auto& apple = result.instruments[0];
    require(apple.stock_locate == 1 && apple.padded_symbol == "AAPL    ",
            "archive rows not ordered by locate");
    const auto& quotes = apple.lifetimes.versions();
    require(quotes.size() == 4 && quotes[0].barrier.ordinal == barrier &&
                quotes[0].successor && quotes[0].successor->ordinal == successor &&
                quotes[0].prices == QuotePrices{102, 115} && quotes[0].lifetime_ns() == 2,
            "archive tie selected the wrong book or ordinal");
    require(quotes[1].barrier.time_ns == 6 && quotes[1].censor == QuoteBoundary::nontrading &&
                quotes[2].barrier.time_ns == 11 && quotes[2].censor == QuoteBoundary::auction &&
                quotes[3].barrier.time_ns == 14 && quotes[3].censor == QuoteBoundary::nontrading,
            "archive bridged a halt, cross, or regular-hours close");
    const auto& other = result.instruments[1].lifetimes.versions();
    require(other.size() == 2 && other[0].barrier.ordinal == other_barrier &&
                other[0].lifetime_ns() == 2 && other[1].censor == QuoteBoundary::nontrading,
            "one instrument's controls leaked into another book");

    require(result.jobs.size() == result.inventory.displayed_deltas &&
                result.jobs.front().ordinal == 6 && result.jobs.front().arrival_ns == 2,
            "archive replay dropped premarket work or included controls");
    const std::vector<std::uint64_t> costs(result.jobs.size(), 1);
    constexpr std::array<std::size_t, 3> shared{0, 0, 0};
    const auto timings = simulate_fifo(result.jobs, costs, shared, 1);
    const auto window = simulate_fifo_window(result.jobs, costs, shared, 1, {4, 6});
    require(window.size() == 4 && window.front().start_ns == 7 &&
                window.back().job.ordinal == barrier && window.back().finish_ns == 11,
            "archive window lost premarket and earlier regular-session backlog");
    const auto isolated = simulate_symbol_fifo(result.jobs, costs);
    // Keep the job clocks valid while breaking the join to the quote ledger.
    auto mismatched = result;
    mismatched.instruments.front().stock_locate = 2;
    try {
        (void)score_lifetimes(mismatched, timings, isolated);
        throw std::logic_error("quote from another book joined to a matching ordinal");
    } catch (const std::invalid_argument&) {
    }
    mismatched = result;
    mismatched.jobs.clear();
    try {
        (void)score_lifetimes(mismatched, {}, {});
        throw std::logic_error("orphan quote accepted without jobs");
    } catch (const std::invalid_argument&) {
    }
    const auto scores = score_lifetimes(result, timings, isolated);
    require(scores.eligible.size() == 2 && scores.expired == 2 && scores.censored == 4 &&
                scores.intrinsic == 2 && scores.isolation_recoverable == 0 &&
                scores.eligible[0].outcome == QuoteOutcome::intrinsic &&
                scores.eligible[0].isolation_delay_ns == 3 &&
                scores.eligible[0].barrier_ordinal == barrier &&
                scores.eligible[0].successor_ordinal == successor &&
                scores.eligible[0].finish_ns == 11 && scores.eligible[0].lifetime_ns == 2,
            "shared replay did not reconcile the archive labels");
    constexpr std::array<std::size_t, 3> dedicated{0, 0, 1};
    auto dedicated_timings = simulate_fifo(result.jobs, costs, dedicated, 2);
    for (std::size_t index = 0; index < isolated.size(); ++index) {
        require(isolated[index].start_ns == dedicated_timings[index].start_ns &&
                    isolated[index].finish_ns == dedicated_timings[index].finish_ns,
                "isolated replay differs from dedicated workers on the archive");
    }
    const auto isolated_scores = score_lifetimes(result, isolated, isolated);
    require(isolated_scores.eligible[0].finish_ns == 8 &&
                isolated_scores.eligible[1].finish_ns == 6,
            "isolated quote clocks differ from the hand calculation");
    const auto dedicated_scores = score_lifetimes(result, dedicated_timings, isolated);
    require(dedicated_scores.eligible[1].finish_ns == 6 && dedicated_scores.eligible[1].expired(),
            "finishing at the successor arrival must count as expired");
    auto invalid_isolated = isolated;
    ++invalid_isolated[3].finish_ns;
    try {
        (void)score_lifetimes(result, timings, invalid_isolated);
        throw std::logic_error("mismatched service cost accepted by label join");
    } catch (const std::invalid_argument&) {
    }
    dedicated_timings.pop_back();
    try {
        (void)score_lifetimes(result, dedicated_timings, isolated);
        throw std::logic_error("missing timing accepted by label join");
    } catch (const std::invalid_argument&) {
    }

    archive[archive.size() - 8] ^= 1;
    require_rejected<std::runtime_error>(archive);
    require_rejected<std::runtime_error>(gzip(fixture.wire.substr(0, fixture.wire.size() - 14)));
}

void verify_operational_halt() {
    ArchiveFixture fixture;
    fixture.event(0, 'O');
    fixture.directory(1);
    fixture.status(1, 1, 'T');
    fixture.event(2, 'Q');
    fixture.add(3, 1, 1, 'B', 100);
    fixture.add(3, 1, 2, 'S', 120);
    fixture.add(4, 1, 3, 'B', 101);
    fixture.frame('h', 1, 5, "AAPL    BH"); // Another market center.
    fixture.add(6, 1, 4, 'B', 102);
    fixture.frame('h', 1, 7, "AAPL    QH");
    fixture.status(8, 1, 'T'); // A regular trading status cannot clear the operational halt.
    fixture.add(9, 1, 5, 'B', 103);
    fixture.frame('h', 1, 10, "AAPL    QT");
    fixture.add(11, 1, 6, 'B', 104);
    fixture.add(12, 1, 7, 'B', 105);
    fixture.event(13, 'M');
    fixture.event(14, 'C');
    const auto result = derive(gzip(fixture.wire));
    const auto& quotes = result.instruments.front().lifetimes.versions();
    require(quotes.size() == 3 && quotes[0].barrier.time_ns == 4 && quotes[0].lifetime_ns() == 2 &&
                quotes[1].barrier.time_ns == 6 && quotes[1].censor == QuoteBoundary::nontrading &&
                quotes[2].barrier.time_ns == 12 && quotes[2].censor == QuoteBoundary::nontrading,
            "operational halt did not mask quotes independently of trading status");
}

void verify_native_window() {
    ArchiveFixture fixture;
    fixture.event(0, 'O');
    fixture.directory(1);
    fixture.directory(2);
    fixture.event(2, 'Q');
    fixture.add(2, 1, 1, 'B', 100);
    fixture.add(2, 1, 2, 'S', 110);
    fixture.add(3, 2, 1, 'B', 200);
    fixture.add(4, 1, 3, 'B', 101);
    std::string deletion;
    append_integer(deletion, 3, 8);
    const auto first_measured = fixture.frame('D', 1, 5, deletion);
    fixture.add(5, 2, 2, 'S', 210);
    fixture.add(7, 1, 4, 'B', 102);
    fixture.event(8, 'M');
    fixture.event(9, 'C');
    const auto archive = gzip(fixture.wire);
    constexpr std::array<std::size_t, 3> owners{0, 0, 1};

    const auto prepare = [&](std::uint64_t warmup, std::size_t limit) {
        std::istringstream input(archive, std::ios::binary);
        return prepare_native_replay_window(input, warmup, {5, 7}, owners, 2, 5, limit);
    };
    const auto short_prefix = prepare(4, 3);
    const auto long_prefix = prepare(2, 6);
    require(short_prefix.first_measured_job == 1 && short_prefix.jobs.size() == 3 &&
                short_prefix.jobs[1].ordinal == first_measured &&
                short_prefix.jobs[1].due_offset_ns == 1 && short_prefix.jobs[2].due_offset_ns == 1 &&
                short_prefix.jobs[1].worker == 0 && short_prefix.jobs[2].worker == 1,
            "window did not preserve half-open bounds, owner routing, or due-time ties");
    require(short_prefix.initial_books.at(1).orders().size() == 2 &&
                short_prefix.initial_books.at(1).bids().contains(100) &&
                !short_prefix.initial_books.at(1).orders().contains(3),
            "initial state did not include the exact prefix before warm-up");
    require(!short_prefix.modeled_prefix_converged() &&
                short_prefix.backlog_at_measurement[0].full_prefix_ns == 12 &&
                short_prefix.backlog_at_measurement[0].warmup_only_ns == 4 &&
                short_prefix.backlog_at_measurement[1].full_prefix_ns == 3 &&
                short_prefix.backlog_at_measurement[1].warmup_only_ns == 0 &&
                long_prefix.modeled_prefix_converged(),
            "modeled carry did not detect insufficient warm-up");

    const auto apply_prefix = [](const InitializedReplayWindow& window, std::size_t count) {
        auto books = window.initial_books;
        for (const auto& job : std::span{window.jobs}.first(count)) {
            books.at(job.delta.header.stock_locate).apply(job.delta);
        }
        return books;
    };
    const auto short_boundary = apply_prefix(short_prefix, short_prefix.first_measured_job);
    const auto long_boundary = apply_prefix(long_prefix, long_prefix.first_measured_job);
    const auto short_end = apply_prefix(short_prefix, short_prefix.jobs.size());
    const auto long_end = apply_prefix(long_prefix, long_prefix.jobs.size());
    const auto paced = run_paced_replay(short_prefix, 8);
    require(paced.valid() && paced.completed_jobs == short_prefix.jobs.size(),
            "initialized archive window did not drain in paced replay");
    for (const auto locate : {1, 2}) {
        require(short_boundary.at(locate).orders() == long_boundary.at(locate).orders() &&
                    short_boundary.at(locate).bids() == long_boundary.at(locate).bids() &&
                    short_boundary.at(locate).asks() == long_boundary.at(locate).asks() &&
                    short_end.at(locate).orders() == long_end.at(locate).orders() &&
                    short_end.at(locate).bids() == long_end.at(locate).bids() &&
                    short_end.at(locate).asks() == long_end.at(locate).asks(),
                "window state differs from replay initialized before any orders");
        require(paced.final_books.at(locate).orders() == long_end.at(locate).orders() &&
                    paced.final_books.at(locate).bids() == long_end.at(locate).bids() &&
                    paced.final_books.at(locate).asks() == long_end.at(locate).asks(),
                "paced replay ended with different orders or levels from serial replay");
    }
    require(!short_end.at(1).orders().contains(3) && !short_end.at(1).orders().contains(4),
            "window did not apply the measured delete or included a job at the end boundary");

    try {
        (void)prepare(4, 2);
        throw std::logic_error("window silently exceeded its job limit");
    } catch (const std::runtime_error&) {
    }
    try {
        std::istringstream input(archive, std::ios::binary);
        (void)prepare_native_replay_window(input, 10, {10, 11}, owners, 2, 5, 3);
        throw std::logic_error("window with no measured jobs was accepted");
    } catch (const std::invalid_argument&) {
    }
    try {
        std::istringstream input(archive, std::ios::binary);
        constexpr std::array<std::size_t, 3> invalid_owners{0, 2, 1};
        (void)prepare_native_replay_window(input, 4, {5, 7}, invalid_owners, 2, 5, 3);
        throw std::logic_error("owner outside the worker range was accepted");
    } catch (const std::invalid_argument&) {
    }
    auto corrupt = archive;
    corrupt[corrupt.size() - 8] ^= 1;
    try {
        std::istringstream input(corrupt, std::ios::binary);
        (void)prepare_native_replay_window(input, 4, {5, 7}, owners, 2, 5, 3);
        throw std::logic_error("window was published before gzip validation");
    } catch (const std::runtime_error&) {
    }
}

void verify_rejected_updates() {
    ArchiveFixture fixture;
    fixture.event(0, 'O');
    fixture.directory(1);
    fixture.add(3, 1, 1, 'B', 100);
    auto inversion = fixture;
    inversion.event(2, 'C');
    require_rejected<std::runtime_error>(gzip(inversion.wire));
    fixture.add(4, 1, 1, 'B', 101);
    fixture.event(5, 'C');
    require_rejected<std::invalid_argument>(gzip(fixture.wire));
}

void verify_native_market_hours() {
    constexpr std::array<std::size_t, 2> owners{0, 0};
    for (const char missing : {'Q', 'M'}) {
        ArchiveFixture fixture;
        fixture.event(0, 'O');
        fixture.directory(1);
        if (missing != 'Q') {
            fixture.event(2, 'Q');
        }
        fixture.add(3, 1, 1, 'B', 100);
        if (missing != 'M') {
            fixture.event(5, 'M');
        }
        fixture.event(6, 'C');

        const auto compressed = gzip(fixture.wire);
        std::istringstream structural(compressed, std::ios::binary);
        require(reconcile_session_inventory(structural).displayed_deltas == 1,
                "structural inventory unexpectedly requires market hours");

        std::istringstream replay(compressed, std::ios::binary);
        const auto label = missing == 'Q' ? "Start of Market Hours (S/Q)" : "End of Market Hours (S/M)";
        try {
            (void)prepare_native_replay_window(replay, 2, {3, 4}, owners, 1, 5, 1);
            throw std::logic_error("native replay initialized without market hours");
        } catch (const std::runtime_error& error) {
            const std::string_view message = error.what();
            require(message.find("(type S): incomplete scoring session: missing ") != std::string_view::npos &&
                        message.ends_with(label),
                    "native replay omitted record context or the missing market-hours event");
        }
    }
}

} // namespace

int main() {
    try {
        verify_scorer_rejection();
        verify_complete_archive();
        verify_operational_halt();
        verify_native_window();
        verify_native_market_hours();
        verify_rejected_updates();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

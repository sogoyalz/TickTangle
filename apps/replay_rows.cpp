#include "ticktangle/busy_period.hpp"
#include "ticktangle/lifetime_scores.hpp"

#include <array>
#include <charconv>
#include <fstream>
#include <iostream>
#include <locale>
#include <stdexcept>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {

template <typename Number>
Number positive_integer(std::string_view text) {
    Number value{};
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size() || value == 0) {
        throw std::invalid_argument("worker count and cost must be positive integers");
    }
    return value;
}

std::unordered_map<std::string, std::size_t> read_owners(const char* path, std::size_t workers) {
    std::ifstream input(path);
    std::unordered_map<std::string, std::size_t> owners;
    for (std::string line; std::getline(input, line);) {
        const auto separator = line.find('\t');
        if (separator == std::string::npos || separator == 0) {
            throw std::invalid_argument("invalid placement row");
        }
        const auto worker_text = std::string_view(line).substr(separator + 1);
        const auto worker = worker_text == "0" ? 0 : positive_integer<std::size_t>(worker_text);
        if (worker >= workers || !owners.emplace(line.substr(0, separator), worker).second) {
            throw std::invalid_argument("invalid placement worker or duplicate symbol");
        }
    }
    if (input.bad() || !input.eof()) {
        throw std::runtime_error("could not read placement owners");
    }
    return owners;
}

} // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 3 && argc != 4) {
            throw std::invalid_argument("usage: replay_rows COST_NS WORKERS [OWNERS_TSV] < archive.gz");
        }
        const auto cost_ns = positive_integer<std::uint64_t>(argv[1]);
        const auto workers = positive_integer<std::size_t>(argv[2]);
        if (workers > 65'535) {
            throw std::invalid_argument("worker count exceeds the stock locate range");
        }

        std::ios::sync_with_stdio(false);
        std::cout.imbue(std::locale::classic());
        const auto archive = ticktangle::derive_archive_quote_lifetimes(std::cin);
        std::vector<std::size_t> owners;
        if (!archive.instruments.empty()) {
            owners.resize(static_cast<std::size_t>(archive.instruments.back().stock_locate) + 1);
        }
        const bool explicit_map = argc == 4;
        const auto named_owners = explicit_map ? read_owners(argv[3], workers) :
                                               std::unordered_map<std::string, std::size_t>{};
        if (explicit_map && named_owners.size() != archive.instruments.size()) {
            throw std::invalid_argument("placement must cover exactly the session directory");
        }
        for (const auto& instrument : archive.instruments) {
            const auto end = instrument.padded_symbol.find_last_not_of(' ');
            const auto symbol = instrument.padded_symbol.substr(0, end + 1);
            owners[instrument.stock_locate] = explicit_map ? named_owners.at(symbol) :
                                                             instrument.stock_locate % workers;
        }
        const std::vector<std::uint64_t> costs(archive.jobs.size(), cost_ns);
        const auto timings = ticktangle::simulate_fifo(archive.jobs, costs, owners, workers);
        const auto isolated = ticktangle::simulate_symbol_fifo(archive.jobs, costs);
        const auto scores = ticktangle::score_lifetimes(archive, timings, isolated);

        using ticktangle::QuoteBoundary;
        constexpr std::array boundary_names{"nontrading", "auction", "missing_side",
                                             "zero_price", "locked_or_crossed", "session_end"};
        static_assert(boundary_names.size() == static_cast<std::size_t>(QuoteBoundary::count));
        constexpr std::array outcomes{"on_time", "intrinsic", "isolation_recoverable"};
        std::cout << "config\t" << cost_ns << '\t' << workers << '\t'
                  << (explicit_map ? "explicit_symbol_map" : "locate_mod_workers")
                  << "\texchange_ns_reject_inversions\tordinal_ties\tfull_session\n";
        std::cout << "totals\t" << archive.inventory.total_messages << '\t'
                  << archive.inventory.registered_instruments << '\t' << timings.size() << '\t'
                  << scores.eligible.size() << '\t' << scores.expired << '\t' << scores.censored
                  << '\t' << scores.intrinsic << '\t' << scores.isolation_recoverable << '\n';
        for (std::size_t type = 0; type < archive.inventory.messages_by_type.size(); ++type) {
            if (const auto count = archive.inventory.messages_by_type[type]; count != 0) {
                std::cout << "message\t" << static_cast<char>(type) << '\t' << count << '\n';
            }
        }
        for (const auto& instrument : archive.instruments) {
            const auto locate = instrument.stock_locate;
            std::cout << "owner\t" << locate << '\t' << owners[locate] << '\t'
                      << instrument.padded_symbol << '\n';
            for (std::size_t reason = 0; reason < boundary_names.size(); ++reason) {
                const auto count = instrument.lifetimes.exclusions(static_cast<QuoteBoundary>(reason));
                if (count != 0) {
                    std::cout << "exclusion\t" << locate << '\t' << boundary_names[reason]
                              << '\t' << count << '\n';
                }
            }
            for (const auto& version : instrument.lifetimes.versions()) {
                std::cout << "version\t" << locate << '\t' << version.barrier.ordinal << '\t'
                          << version.barrier.time_ns << '\t' << version.prices.bid_ticks << '\t'
                          << version.prices.ask_ticks << '\t';
                if (version.successor) {
                    std::cout << version.successor->ordinal << '\t' << version.successor->time_ns << "\t-\n";
                } else {
                    std::cout << "-\t-\t" << boundary_names.at(static_cast<std::size_t>(version.censor.value()))
                              << '\n';
                }
            }
        }
        for (std::size_t index = 0; index < timings.size(); ++index) {
            const auto& timing = timings[index];
            const auto& own = isolated[index];
            std::cout << "job\t" << timing.job.ordinal << '\t' << timing.job.stock_locate << '\t'
                      << static_cast<char>(timing.job.message_type) << '\t' << timing.worker << '\t'
                      << timing.job.arrival_ns << '\t' << timing.start_ns << '\t' << timing.finish_ns
                      << '\t' << own.start_ns << '\t' << own.finish_ns << '\n';
        }
        for (const auto& score : scores.eligible) {
            std::cout << "score\t" << score.stock_locate << '\t' << score.barrier_ordinal << '\t'
                      << score.successor_ordinal << '\t' << score.lifetime_ns << '\t'
                      << score.finish_ns << '\t' << score.expired() << '\t' << score.isolated_finish_ns
                      << '\t' << score.isolation_delay_ns << '\t'
                      << outcomes.at(static_cast<std::size_t>(score.outcome)) << '\n';
        }
        if (scores.expired != 0) {
            const ticktangle::BusyPeriodIndex busy(timings);
            constexpr std::size_t witness_limit = 8;
            std::array<std::size_t, 3> emitted{};
            constexpr std::array roles{"completed_before_arrival", "in_service", "queued_ahead"};
            for (const auto& score : scores.eligible) {
                auto& count = emitted.at(static_cast<std::size_t>(score.outcome));
                if (!score.expired() || count == witness_limit) {
                    continue;
                }
                ++count;
                const auto witness = busy.trace(score.barrier_ordinal);
                if (witness.target_only_finish_ns != score.isolated_finish_ns) {
                    throw std::logic_error("busy-period replay disagrees with full isolation");
                }
                const auto& barrier = witness.barrier;
                std::cout << "busy\t" << score.barrier_ordinal << '\t' << barrier.worker << '\t'
                          << witness.begin_ns << '\t' << barrier.job.arrival_ns << '\t'
                          << barrier.start_ns << '\t' << barrier.finish_ns << '\t'
                          << witness.target_only_finish_ns << '\n';
                for (const auto& preceding : witness.preceding) {
                    const auto& job = preceding.timing;
                    std::cout << "ahead\t" << score.barrier_ordinal << '\t' << job.job.ordinal << '\t'
                              << job.job.stock_locate << '\t' << job.start_ns << '\t' << job.finish_ns << '\t'
                              << roles.at(static_cast<std::size_t>(preceding.role)) << '\t'
                              << preceding.remaining_ns << '\n';
                }
                const auto deadline = barrier.job.arrival_ns + score.lifetime_ns;
                for (const auto& removal : witness.remove_each_rival(deadline)) {
                    std::cout << "remove\t" << score.barrier_ordinal << '\t' << removal.stock_locate
                              << '\t' << removal.finish_ns << '\t' << removal.advance_ns
                              << '\t' << removal.rescued << '\n';
                }
            }
        }
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("could not write replay rows");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

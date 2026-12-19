#include "replay_history.hpp"

#include <array>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <locale>
#include <map>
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

void write_busy_period(ReplayHistory& history, const ReplayVersionRow& witness) {
    const auto index = witness.timing.job_index;
    const auto barrier = history.job_at(index);
    const auto begin = history.job_at(barrier.busy_begin).start_ns;
    const auto target = barrier.job.stock_locate;
    const auto worker = history.owner(target);
    const auto arrival = barrier.job.arrival_ns;
    const auto ordinal = barrier.job.ordinal;
    const auto finish = witness.timing.finish_ns;
    const auto deadline = witness.version.successor->time_ns;
    std::cout << "busy\t" << ordinal << '\t' << worker << '\t' << begin << '\t' << arrival << '\t'
              << barrier.start_ns << '\t' << finish << '\t' << witness.timing.isolated_finish_ns << '\n';

    std::map<std::uint16_t, std::uint64_t> removals;
    auto shared_ready = begin;
    auto isolated_ready = begin;
    const auto complete = [&](auto ready, auto due) { return std::max(ready, due) + history.cost_ns; };
    history.for_each_job(barrier.busy_begin, index, [&](const ReplayJobRow& preceding) {
        const auto locate = preceding.job.stock_locate;
        if (history.owner(locate) != worker) {
            return;
        }
        const auto end = preceding.start_ns + history.cost_ns;
        const auto role = end <= arrival ? "completed_before_arrival" :
                          preceding.start_ns < arrival ? "in_service" : "queued_ahead";
        const auto remaining = end > arrival ? end - std::max(preceding.start_ns, arrival) : 0;
        std::cout << "ahead\t" << ordinal << '\t' << preceding.job.ordinal << '\t' << locate << '\t'
                  << preceding.start_ns << '\t' << end << '\t' << role << '\t' << remaining << '\n';

        if (locate == target) {
            isolated_ready = complete(isolated_ready, preceding.job.arrival_ns);
        } else {
            // Before the rival's first job, removing it leaves the shared prefix unchanged.
            removals.try_emplace(locate, shared_ready);
        }
        for (auto& [rival, ready] : removals) {
            if (rival != locate) {
                ready = complete(ready, preceding.job.arrival_ns);
            }
        }
        shared_ready = end;
    });
    if (complete(isolated_ready, arrival) != witness.timing.isolated_finish_ns) {
        throw std::logic_error("busy-period replay disagrees with full isolation");
    }
    for (const auto& [rival, ready] : removals) {
        const auto result = complete(ready, arrival);
        std::cout << "remove\t" << ordinal << '\t' << rival << '\t' << result << '\t' << finish - result
                  << '\t' << (result < deadline) << '\n';
    }
}

void write_versions(ReplayHistory& history, const ticktangle::InstrumentQuoteLifetimes& instrument) {
    using ticktangle::QuoteBoundary;
    using ticktangle::quote_boundary_names;
    const auto locate = instrument.stock_locate;
    std::cout << "owner\t" << locate << '\t' << history.owner(locate) << '\t' << instrument.padded_symbol << '\n';
    for (std::size_t reason = 0; reason < quote_boundary_names.size(); ++reason) {
        if (const auto count = instrument.lifetimes.exclusions(static_cast<QuoteBoundary>(reason)); count != 0) {
            std::cout << "exclusion\t" << locate << '\t' << quote_boundary_names[reason] << '\t' << count << '\n';
        }
    }
    history.for_each_version(locate, [&](const ReplayVersionRow& row) {
        const auto& version = row.version;
        std::cout << "version\t" << locate << '\t' << version.barrier.ordinal << '\t' << version.barrier.time_ns
                  << '\t' << version.prices.bid_ticks << '\t' << version.prices.ask_ticks << '\t';
        if (version.successor) {
            std::cout << version.successor->ordinal << '\t' << version.successor->time_ns << "\t-\n";
        } else {
            std::cout << "-\t-\t" << quote_boundary_names.at(static_cast<std::size_t>(version.censor.value())) << '\n';
        }
    });
}

void write_scores(ReplayHistory& history, const std::vector<ticktangle::InstrumentQuoteLifetimes>& instruments) {
    constexpr std::array outcomes{"on_time", "intrinsic", "isolation_recoverable"};
    constexpr std::size_t witness_limit = 8;
    std::array<std::size_t, 3> witness_counts{};
    std::vector<ReplayVersionRow> witnesses;
    for (const auto& instrument : instruments) {
        history.for_each_version(instrument.stock_locate, [&](const ReplayVersionRow& row) {
            const auto& version = row.version;
            if (!version.successor) {
                return;
            }
            const auto finish = row.timing.finish_ns;
            const auto own = row.timing.isolated_finish_ns;
            const auto deadline = version.successor->time_ns;
            const auto outcome = ticktangle::classify_lifetime(finish, own, deadline);
            const auto label = static_cast<std::size_t>(outcome);
            const auto expired = outcome != ticktangle::QuoteOutcome::on_time;
            std::cout << "score\t" << instrument.stock_locate << '\t' << version.barrier.ordinal << '\t'
                      << version.successor->ordinal << '\t' << deadline - version.barrier.time_ns << '\t'
                      << finish << '\t' << expired << '\t' << own << '\t' << finish - own << '\t'
                      << outcomes.at(label) << '\n';
            if (expired && witness_counts[label] < witness_limit) {
                ++witness_counts[label];
                witnesses.push_back(row);
            }
        });
    }
    for (const auto& witness : witnesses) {
        write_busy_period(history, witness);
    }
}

} // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string_view(argv[1]) == "--scratch-layout") {
            // Query the replay binary's ABI without opening an archive. The path
            // is the last field and may itself contain tabs or newlines.
            std::cout << sizeof(ReplayJobRow) << '\t' << sizeof(ReplayVersionRow) << '\t'
                      << sizeof(std::uint64_t) << '\t' << ReplayHistory::block_rows << '\t'
                      << std::filesystem::temp_directory_path().string() << std::flush;
            if (!std::cout) {
                throw std::runtime_error("could not write scratch layout");
            }
            return 0;
        }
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
        const bool explicit_map = argc == 4;
        const auto named_owners = explicit_map ? read_owners(argv[3], workers) :
                                               std::unordered_map<std::string, std::size_t>{};
        ReplayHistory history(workers, cost_ns);
        const ticktangle::ArchiveQuoteSink sink{
            [&](std::uint16_t locate, const std::string& padded_symbol) {
                const auto symbol = padded_symbol.substr(0, padded_symbol.find_last_not_of(' ') + 1);
                history.assign(locate, explicit_map ? named_owners.at(symbol) : locate % workers);
            },
            [&](const ticktangle::ReplayJob& job) { return history.add_job(job); },
            [&](std::uint16_t locate, const ticktangle::QuoteVersion& version, ticktangle::QuoteTiming timing) {
                history.add_version(locate, version, timing);
            },
        };
        const auto archive = ticktangle::derive_archive_quote_lifetimes(std::cin, &sink);
        if (explicit_map && named_owners.size() != archive.instruments.size()) {
            throw std::invalid_argument("placement must cover exactly the session directory");
        }
        history.flush();

        std::cout << "config\t" << cost_ns << '\t' << workers << '\t'
                  << (explicit_map ? "explicit_symbol_map" : "locate_mod_workers")
                  << "\texchange_ns_reject_inversions\tordinal_ties\tfull_session\n";
        std::cout << "totals\t" << archive.inventory.total_messages << '\t'
                  << archive.inventory.registered_instruments << '\t' << history.job_count() << '\t'
                  << history.eligible() << '\t' << history.outcomes[1] + history.outcomes[2] << '\t'
                  << history.censored << '\t' << history.outcomes[1] << '\t' << history.outcomes[2] << '\n';
        for (std::size_t type = 0; type < archive.inventory.messages_by_type.size(); ++type) {
            if (const auto count = archive.inventory.messages_by_type[type]; count != 0) {
                std::cout << "message\t" << static_cast<char>(type) << '\t' << count << '\n';
            }
        }
        for (const auto& instrument : archive.instruments) {
            write_versions(history, instrument);
        }
        history.for_each_job(0, history.job_count(), [&](const ReplayJobRow& row) {
            const auto& job = row.job;
            std::cout << "job\t" << job.ordinal << '\t' << job.stock_locate << '\t'
                      << static_cast<char>(job.message_type) << '\t' << history.owner(job.stock_locate) << '\t'
                      << job.arrival_ns << '\t' << row.start_ns << '\t' << row.start_ns + cost_ns << '\t'
                      << row.isolated_start_ns << '\t' << row.isolated_start_ns + cost_ns << '\n';
        });
        write_scores(history, archive.instruments);
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("could not write replay rows");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

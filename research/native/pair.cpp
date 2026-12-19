#include "ticktangle/lifetime_scores.hpp"
#include "owner.hpp"
#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
using namespace ticktangle;
using N = std::uint64_t;
constexpr N open_ns = 34200000000000ULL, close_ns = 57600000000000ULL;

#include <map>
int main(int argc, char **argv) try {
  if (argc != 2 && argc != 3)
    return 2;
  std::ifstream mapfile(argv[1]);
  std::map<std::string, unsigned> cpu, control;
  std::string line;
  while (std::getline(mapfile, line)) {
    auto i = line.find('\t');
    if (!i || i == line.npos || (line.back() != '0' && line.back() != '1') ||
        !cpu.emplace(line.substr(0, i), line.back() - '0').second)
      throw std::runtime_error("bad map");
#ifdef TT_TWO_MAPS
    if (i + 4 != line.size() || line[i + 2] != '\t' ||
        (line[i + 1] != '0' && line[i + 1] != '1'))
      throw std::runtime_error("expected two maps");
    control.emplace(line.substr(0, i), line[i + 1] - '0');
#else
    if (i + 2 != line.size())
      throw std::runtime_error("expected one map");
#endif
  }
  if (!mapfile.eof() || cpu.empty())
    throw std::runtime_error("missing map");
  std::array<unsigned, 65536> hash_owner{}, cpu_owner{};
  std::array<N, 65536> own{};
  std::array<N, 2> h{}, c{}, hl{}, cl{};
  N jobs = 0, fallback = 0, versions = 0, censored = 0, eligible = 0,
    intrinsic = 0, hp = 0, cp = 0, rescues = 0, harms = 0, both = 0;
  struct Row {
    std::string name;
    N n = 0, i = 0, x = 0, y = 0, b = 0, z = 0;
  };
  std::vector<Row> rows(65536);
  ArchiveQuoteSink sink{
      [&](auto loc, std::string name) {
        name.erase(name.find_last_not_of(' ') + 1);
        rows[loc].name = name;
        hash_owner[loc] =
            control.contains(name) ? control.at(name) : owner(name, 1);
        fallback += !cpu.contains(name);
        cpu_owner[loc] = cpu.contains(name) ? cpu.at(name) : hash_owner[loc];
      },
      [&](const ReplayJob &j) {
        auto l = j.stock_locate;
        auto a = hash_owner[l], b = cpu_owner[l];
        auto step = [&](N &t) { t = std::max(t, j.arrival_ns) + 300; };
        step(h[a]);
        step(c[b]);
        step(own[l]);
        ++hl[a];
        ++cl[b];
        if (++jobs % 50000000 == 0)
          std::cerr << jobs << " updates\n";
        QuoteTiming t;
        t.finish_ns = h[a];
        t.cpu_finish_ns = c[b];
        t.isolated_finish_ns = own[l];
        t.job_index = jobs - 1;
        return t;
      },
      [&](auto loc, const QuoteVersion &v, QuoteTiming t) {
        auto &row = rows[loc];
        if (v.barrier.time_ns < open_ns)
          throw std::runtime_error("early barrier");
        if (v.barrier.time_ns >= close_ns)
          return;
        ++versions;
        if (v.censor || !v.successor || v.successor->time_ns >= close_ns) {
          ++row.z;
          ++censored;
          return;
        }
        ++row.n;
        ++eligible;
        auto d = v.successor->time_ns, iso = t.isolated_finish_ns;
        if (d <= v.barrier.time_ns || iso < v.barrier.time_ns + 300 ||
            std::min(t.finish_ns, t.cpu_finish_ns) < iso)
          throw std::runtime_error("invalid paired timing");
        if (iso >= d) {
          ++row.i;
          ++intrinsic;
          return;
        }
        bool x = t.finish_ns >= d, y = t.cpu_finish_ns >= d;
        row.x += x;
        row.y += y;
        row.b += x && y;
        hp += x;
        cp += y;
        rescues += x && !y;
        harms += y && !x;
        both += x && y;
      }};
  auto r = derive_archive_quote_lifetimes(std::cin, &sink);
  if (!eligible || r.inventory.displayed_deltas != jobs ||
      versions != eligible + censored || hp != rescues + both ||
      cp != harms + both || eligible < intrinsic + rescues + harms + both)
    throw std::runtime_error("unreconciled");
  if (argc == 3) {
    if (std::filesystem::exists(argv[2]))
      throw std::runtime_error("ledger already exists");
    std::ofstream out(argv[2]);
    for (auto &r : rows)
      if (!r.name.empty())
        out << r.name << '\t' << r.n << '\t' << r.i << '\t' << r.x << '\t'
            << r.y << '\t' << r.b << '\t' << r.z << '\n';
    out.close();
    if (!out)
      throw std::runtime_error("symbol export failed");
  }
  std::cout << "frames " << r.inventory.total_messages << "\njobs " << jobs
            << "\nfallback " << fallback
#ifdef TT_TWO_MAPS
            << "\ncontrol0 " << hl[0] << "\ncontrol1 " << hl[1]
            << "\ncandidate0 " << cl[0] << "\ncandidate1 " << cl[1]
#else
            << "\nhash0 " << hl[0] << "\nhash1 " << hl[1] << "\ncpu0 " << cl[0]
            << "\ncpu1 " << cl[1]
#endif
            << "\nversions " << versions << "\ncensored " << censored
            << "\neligible " << eligible << "\nintrinsic " << intrinsic
#ifdef TT_TWO_MAPS
            << "\ncontrol " << hp << "\ncandidate " << cp
#else
            << "\nhash " << hp << "\ncpu " << cp
#endif
            << "\nrescues " << rescues << "\nharms " << harms << "\nboth "
            << both << "\n";
  std::cout.flush();
  return !std::cout;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}

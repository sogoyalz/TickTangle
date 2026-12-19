#include "ticktangle/lifetime_scores.hpp"
#include "owner.hpp"
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
using namespace ticktangle;
using N = std::uint64_t;
constexpr N open_ns = 34200000000000ULL, close_ns = 57600000000000ULL;

#include <map>
#include <set>
#include <sstream>
struct Map {
  unsigned cpu, wide, group;
};
struct Totals {
  N n = 0, i = 0, x = 0, y = 0, r = 0, h = 0;
  void add(const std::array<N, 3> &f, N deadline) {
    if (std::min(f[0], f[1]) < f[2] || !f[2])
      throw std::runtime_error("clock dominance");
    ++n;
    if (f[2] >= deadline) {
      ++i;
      return;
    }
    bool a = f[0] >= deadline, b = f[1] >= deadline;
    x += a;
    y += b;
    r += a && !b;
    h += b && !a;
  }
  void print() {
    std::cout << ' ' << n << ' ' << i << ' ' << x << ' ' << y << ' ' << r << ' '
              << h << '\n';
  }
};
int main(int argc, char **argv) try {
  if (argc != 2)
    return 2;
  std::ifstream in(argv[1]);
  std::map<std::string, Map> maps;
  std::string line;
  while (std::getline(in, line)) {
    auto i = line.find('\t');
    Map m;
    std::istringstream s(line.substr(i + 1));
    if (!i || i == line.npos || !(s >> m.cpu >> m.wide >> m.group) ||
        !(s >> std::ws).eof() || m.cpu > 1 || m.wide > 3 || m.group > 2 ||
        !maps.emplace(line.substr(0, i), m).second)
      throw std::runtime_error("map");
  }
  if (!in.eof() || maps.empty())
    throw std::runtime_error("missing map");
  constexpr N costs[] = {300, 50, 100, 225, 375, 600, 1000, 300, 300, 300, 300};
  std::vector<Map> assigned(65536);
  std::vector<unsigned> hashes(65536);
  std::vector<std::array<N, 11>> own(65536);
  N hash[11][4]{}, cpu[11][4]{}, jobs = 0, censored = 0;
  Totals totals[11], minutes[390], targets;
  std::set<std::string> present;
  ArchiveQuoteSink sink{
      [&](auto l, std::string name) {
        name.erase(name.find_last_not_of(' ') + 1);
        auto h = hashes[l] = owner(name, 3);
        auto m = assigned[l] =
            maps.contains(name) ? maps.at(name) : Map{h % 2, h, 2};
        if (!m.group)
          present.insert(name);
      },
      [&](const ReplayJob &j) {
        auto l = j.stock_locate;
        auto m = assigned[l];
        auto h = hashes[l];
        QuoteTiming t;
        for (unsigned k = 0; k < 11; ++k) {
          if (k >= 9 && m.group > k - 9)
            continue;
          auto step = [&](N &v) {
            return v = std::max(v, j.arrival_ns) + costs[k];
          };
          auto a = k == 7   ? 0
                   : k == 8 ? h
                            : h % 2,
               b = k == 7   ? 0
                   : k == 8 ? m.wide
                            : m.cpu;
          t.clocks[k] = {step(hash[k][a]), step(cpu[k][b]), step(own[l][k])};
        }
        if (++jobs % 100000000 == 0)
          std::cerr << jobs << " updates\n";
        return t;
      },
      [&](auto loc, const QuoteVersion &v, const QuoteTiming &t) {
        auto a = v.barrier.time_ns;
        if (a < open_ns)
          throw std::runtime_error("early");
        if (a >= close_ns)
          return;
        if (v.censor || !v.successor || v.successor->time_ns >= close_ns) {
          ++censored;
          return;
        }
        auto d = v.successor->time_ns;
        if (d <= a)
          throw std::runtime_error("deadline");
        for (int k = 0; k < 9; k++)
          totals[k].add(t.clocks[k], d);
        minutes[(a - open_ns) / 60000000000ULL].add(t.clocks[0], d);
        if (!assigned[loc].group) {
          for (int arm = 0; arm < 2; arm++)
            if (t.clocks[9][arm] > t.clocks[10][arm] ||
                t.clocks[10][arm] > t.clocks[0][arm])
              throw std::runtime_error("nested");
          totals[9].add(t.clocks[9], d);
          totals[10].add(t.clocks[10], d);
          targets.add(t.clocks[0], d);
        }
      }};
  auto result = derive_archive_quote_lifetimes(std::cin, &sink);
  if (result.inventory.displayed_deltas != jobs || !totals[0].n ||
      totals[7].r || totals[7].h)
    throw std::runtime_error("inventory");
  std::cout << "session " << result.inventory.total_messages << ' ' << jobs
            << ' ' << censored << '\n';
  for (auto &name : present)
    std::cout << "target " << name << '\n';
  for (int i = 0; i < 11; i++) {
    std::cout << "case " << i;
    totals[i].print();
  }
  std::cout << "case 11";
  targets.print();
  for (int i = 0; i < 390; i++) {
    std::cout << "minute " << i;
    minutes[i].print();
  }
  std::cout.flush();
  return !std::cout;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}

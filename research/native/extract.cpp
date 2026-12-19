#include "ticktangle/session_inventory.hpp"
#include <array>
#include <iostream>
#include <map>
#include <vector>
using namespace ticktangle;
int main() try {
  std::array<uint64_t, 65536> jobs{};
  std::map<std::string, unsigned> directory;
  std::array<unsigned, 65536> count{};
  std::array<std::string, 65536> names;
  std::vector<unsigned> active;
  uint64_t bucket = 0, volume = 0;
  auto flush = [&]() {
    for (auto loc : active) {
      if (volume > 333)
        std::cout << bucket << '\t' << names[loc] << '\t' << count[loc] << '\n';
      count[loc] = 0;
    }
    active.clear();
    volume = 0;
  };
  uint64_t last = 0;
  auto inv = read_session_archive(
      std::cin,
      [&](auto ordinal, auto h, auto body, const auto &reg, const auto &delta) {
        if (h.timestamp_ns < last)
          throw std::runtime_error("clock");
        last = h.timestamp_ns;
        if (h.message_type == 'S')
          std::cerr << "signal " << char(body[11]) << " " << last << std::endl;
        if (h.message_type == 'R') {
          auto name = reg.resolve(h.stock_locate)->padded_symbol;
          name.erase(name.find_last_not_of(' ') + 1);
          names[h.stock_locate] = name;
          if (name.empty() ||
              directory.emplace(name, h.stock_locate).first->second !=
                  h.stock_locate)
            throw std::runtime_error("directory");
        }
        if (delta) {
          auto current = last / 100000;
          if (current != bucket) {
            flush();
            bucket = current;
          }
          if (!count[h.stock_locate]++)
            active.push_back(h.stock_locate);
          ++volume;
          ++jobs[h.stock_locate];
        }
        if (ordinal % 100000000 == 0)
          std::cerr << ordinal << " frames\n";
      },
      MarketHoursRequirement::required);
  flush();
  if (!inv.displayed_deltas || directory.size() != inv.registered_instruments)
    throw std::runtime_error("inventory");
  std::cerr << "total " << inv.total_messages << " " << inv.displayed_deltas
            << " " << directory.size() << std::endl;
  for (auto &[name, loc] : directory)
    std::cout << "T\t" << name << '\t' << jobs[loc] << '\n';
  std::cout.flush();
  return !std::cout;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}

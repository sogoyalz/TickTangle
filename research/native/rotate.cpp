#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

using U = uint32_t;
constexpr U period = 3000000;
struct Entry { U bucket, loc, jobs; };
struct Group {
  U bucket = 0, volume = 0;
  std::vector<U> counts = std::vector<U>(65536);
  std::vector<U> active;

  void flush(U arm, U segment, U width, std::vector<Entry>& sparse,
             std::vector<U>& peaks) {
    for (auto l : active) {
      U n = counts[l];
      if (arm == 2) {
        sparse.push_back({bucket,l,n});
        peaks[l] = std::max(peaks[l],n);
      }
      if (uint64_t(volume)*300 > width*5000)
        std::cout << arm << ' ' << segment << ' ' << bucket << ' ' << l << ' ' << n << '\n';
      counts[l] = 0;
    }
    active.clear();
    volume = 0;
  }
};

int main(int argc, char** argv) try {
  if (argc != 2 || std::string(argv[1]).size()!=1 || *argv[1]<'0' || *argv[1]>'3')
    return 2;
  U day = *argv[1]-'0';
  std::ios::sync_with_stdio(false);
  std::array<Group,6> groups;
  std::vector<Entry> sparse;
  std::vector<U> bins(period), shift(65536), peak(65536), totals(65536);
  constexpr U widths[]{2,2,20,20,200,200};
  U segment = 0, last = 0;
  auto finish = [&] {
    for (U a=0;a<6;++a) groups[a].flush(a,segment,widths[a],sparse,peak);
    if (sparse.empty()) throw std::runtime_error("empty training segment");
    std::vector<U> count(65536), high(65536);
    for (auto e : sparse) {
      count[e.loc]+=e.jobs;
      high[e.loc]=std::max(high[e.loc],e.jobs);
    }
    for (U r=0;r<19;++r) {
      std::seed_seq init{1729u+r, day, segment};
      std::mt19937 rng(init);
      // Rejection sampling avoids modulo bias and library-specific distributions.
      for (auto& offset : shift) {
        U x;
        do { x=rng(); } while (x >= (uint64_t(1)<<32)/period*period);
        offset=x%period;
      }
      std::fill(bins.begin(),bins.end(),0);
      auto position = [&](Entry e) { return (e.bucket+shift[e.loc])%period; };
      std::vector<U> moved(65536), maximum(65536), previous(65536);
      for (auto e : sparse) {
        U b=position(e);
        // Invert the translation and check strict order per symbol. This
        // rules out collisions within a symbol, including at wraparound.
        U original=(b+period-shift[e.loc])%period;
        if (original!=e.bucket || original<previous[e.loc])
          throw std::runtime_error("non-bijective shift");
        previous[e.loc]=original+1;
        moved[e.loc]+=e.jobs;
        maximum[e.loc]=std::max(maximum[e.loc],e.jobs);
        bins[b]+=e.jobs;
      }
      if (moved!=count || maximum!=high)
        throw std::runtime_error("shift changed volume or peak");
      for (auto e : sparse) {
        U b=position(e);
        if (bins[b]>333)
          std::cout << 6+r << ' ' << segment << ' ' << b << ' ' << e.loc << ' ' << e.jobs << '\n';
      }
    }
    sparse.clear();
  };
  uint64_t word;
  while (std::cin.read(reinterpret_cast<char*>(&word),8)) {
    if ((word>>16)>=180000000 || (word>>16)<last || !(word&65535))
      throw std::runtime_error("invalid training record");
    last=word>>16;
    U loc=word&65535;
    if (last/60000000!=segment) {
      finish();
      if (++segment!=last/60000000) throw std::runtime_error("skipped segment");
    }
    ++totals[loc];
    for (U a=0;a<6;++a) {
      auto& g=groups[a];
      U b=(last%60000000+(a%2)*widths[a]/2)/widths[a];
      if (b!=g.bucket) {
        g.flush(a,segment,widths[a],sparse,peak);
        g.bucket=b;
      }
      if (!g.counts[loc]++) g.active.push_back(loc);
      ++g.volume;
    }
  }
  if (!std::cin.eof() || std::cin.gcount() || segment!=2)
    throw std::runtime_error("incomplete stream");
  finish();
  for (U l=1;l<65536;++l) if(totals[l])
    std::cout<<"T "<<l<<' '<<totals[l]<<' '<<peak[l]<<'\n';
  std::cout.flush();
  return !std::cout;
} catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }

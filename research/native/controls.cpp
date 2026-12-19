#include "ticktangle/lifetime_scores.hpp"
#include "owner.hpp"
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
using namespace ticktangle;
using N = std::uint64_t;
constexpr N open_ns=34200000000000ULL, close_ns=57600000000000ULL;
constexpr unsigned arms=27;
using Assignment=std::array<unsigned char,arms>;
struct Result {
  N misses=0, rescues=0, harms=0, both=0;
  N ready[2]{}, load[2]{};
};

int main(int argc,char** argv) try {
  if(argc!=2) return 2;
  std::ifstream file(argv[1]);
  std::map<std::string,Assignment> maps;
  std::string line;
  while(std::getline(file,line)){
    auto i=line.find('\t');
    if(!i || i>8 || line.size()!=i+1+arms || line[i-1]==' ' ||
       line.find_first_not_of("01",i+1)!=line.npos)
      throw std::runtime_error("invalid assignment");
    Assignment a;
    for(unsigned k=0;k<arms;++k) a[k]=line[i+1+k]-'0';
    if(!maps.emplace(line.substr(0,i),a).second) throw std::runtime_error("duplicate symbol");
  }
  if(!file.eof() || maps.empty()) throw std::runtime_error("incomplete map");
  std::vector<Assignment> assigned(65536);
  std::vector<N> isolated(65536);
  std::array<Result,arms> results{};
  N jobs=0, fallback=0, censored=0, eligible=0, intrinsic=0;
  ArchiveQuoteSink sink{
    [&](auto loc,std::string name){
      name.erase(name.find_last_not_of(' ')+1);
      if(maps.contains(name)) assigned[loc]=maps.at(name);
      else { assigned[loc].fill(owner(name,1)); ++fallback; }
    },
    [&](const ReplayJob& j){
      auto l=j.stock_locate;
      auto step=[&](N& t){return t=std::max(t,j.arrival_ns)+300;};
      QuoteTiming t;
      t.isolated_finish_ns=step(isolated[l]);
      t.job_index=jobs++;
      for(unsigned k=0;k<arms;++k){
        auto w=assigned[l][k];
        ++results[k].load[w];
        t.finishes[k]=step(results[k].ready[w]);
      }
      t.finish_ns=t.finishes[0];
      if(jobs%50000000==0) std::cerr<<jobs<<" jobs\n";
      return t;
    },
    [&](auto,const QuoteVersion& v,QuoteTiming t){
      if(v.barrier.time_ns<open_ns) throw std::runtime_error("early barrier");
      if(v.barrier.time_ns>=close_ns) return;
      if(v.censor || !v.successor || v.successor->time_ns>=close_ns){++censored;return;}
      ++eligible;
      auto d=v.successor->time_ns, iso=t.isolated_finish_ns;
      if(d<=v.barrier.time_ns || iso<v.barrier.time_ns+300 ||
         *std::min_element(t.finishes.begin(),t.finishes.end())<iso)
        throw std::runtime_error("impossible service");
      if(iso>=d){++intrinsic;return;}
      bool cpu=t.finishes[0]>=d;
      for(unsigned k=0;k<arms;++k){
        auto& r=results[k];
        bool miss=t.finishes[k]>=d;
        r.misses+=miss;
        r.rescues+=cpu&&!miss;
        r.harms+=!cpu&&miss;
        r.both+=cpu&&miss;
      }
    }};
  auto inv=derive_archive_quote_lifetimes(std::cin,&sink).inventory;
  if(!eligible || jobs!=inv.displayed_deltas) throw std::runtime_error("bad inventory");
  for(auto& r:results)
    if(r.load[0]+r.load[1]!=jobs || r.misses!=r.both+r.harms ||
       results[0].misses!=r.both+r.rescues || intrinsic+r.both+r.rescues+r.harms>eligible)
      throw std::runtime_error("bad ledger");
  std::cout<<inv.total_messages<<' '<<jobs<<' '<<eligible<<' '<<intrinsic<<' '<<censored<<' '<<fallback<<'\n';
  for(auto& r:results)
    std::cout<<r.misses<<' '<<r.rescues<<' '<<r.harms<<' '<<r.both<<' '<<r.load[0]<<' '<<r.load[1]<<'\n';
  std::cout.flush();
  return !std::cout;
} catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}

#include "ticktangle/session_inventory.hpp"
#include <algorithm>
#include <array>
#include <iostream>
#include <map>
#include <stdexcept>
using namespace ticktangle;
int main() try {
  constexpr uint64_t sec=1000000000ULL;
  constexpr std::array<uint64_t,3> starts{34200*sec,43200*sec,57300*sec};
  std::map<unsigned,std::string> names;
  uint64_t last=0,kept=0;
  std::ios::sync_with_stdio(false);
  auto inv=read_session_archive(std::cin,[&](auto ordinal,auto h,auto,const auto& registry,const auto& delta){
    if(h.timestamp_ns<last)throw std::runtime_error("clock");
    last=h.timestamp_ns;
    if(h.message_type=='R'){
      auto s=registry.resolve(h.stock_locate)->padded_symbol;
      s.erase(s.find_last_not_of(' ')+1);
      names.emplace(h.stock_locate,s);
    }
    if(delta){
      for(unsigned k=0;k<starts.size();++k)if(last>=starts[k] && last-starts[k]<300*sec){
        // All bucket edges are multiples of 5 us. Keep exactly the needed resolution.
        uint64_t word=(((last-starts[k])/5000+k*60000000ULL)<<16)|h.stock_locate;
        std::cout.write(reinterpret_cast<char*>(&word),sizeof word);
        ++kept;
      }
    }
    if(ordinal%200000000==0)std::cerr<<ordinal<<" frames\n";
  },MarketHoursRequirement::required);
  for(auto& [loc,name]:names)std::cerr<<"R\t"<<loc<<"\t"<<name<<"\n";
  std::cerr<<"total "<<inv.total_messages<<" "<<inv.displayed_deltas<<" "<<kept<<"\n";
  std::cout.flush();return !std::cout;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}

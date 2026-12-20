#include <charconv>
#include <string_view>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include <future>
#include <sstream>
#include "ticktangle/order_book.hpp"
#ifdef TT_OPENSSL
#include <openssl/sha.h>
#else
#include <CommonCrypto/CommonDigest.h>
#endif
#include <zstd.h>
#include <array>
#include <fstream>
#include <iostream>
#include <vector>
#include <memory>
#include <algorithm>
#include <stdexcept>
#include <span>
#include <cstdint>
#include <cstring>
using namespace ticktangle;
using N=uint64_t;
void require(bool ok){if(!ok)throw std::runtime_error("index consistency check failed");}
N parse_number(std::string_view text) {
 N value{};
 const auto end=text.data()+text.size();
 const auto parsed=std::from_chars(text.data(),end,value);
 require(parsed.ec==std::errc{} && parsed.ptr==end);
 return value;
}
struct Wire{
 N seq,time;
 unsigned size,loc;
 std::array<std::byte,64> raw;
};
struct Stock{
 unsigned loc;
 std::string name;
 char state='H',halt='T';
 N seq=0,t=0;
 size_t fetched=0;
 OrderBook book;
 Stock(unsigned l,std::string n):loc(l),name(n),book(l){}
 bool apply(const Wire& w){
  auto c=[&](int i){return char(w.raw[i]);};
  switch(c(0)){
   case 'H':require(w.size==25);state=c(19);break;
   case 'h':require(w.size==21);if(c(19)=='Q')halt=c(20);break;
   case 'Q':case 'P':break;
   default:book.apply(decode_order_delta({w.raw.data(),w.size}));return true;
  }
  return false;
 }
 void write(){
   const auto& orders=book.orders();
   require(orders.size()<=1000000);
   std::cout<<loc<<' '<<name<<' '<<state<<' '<<halt<<' '<<orders.size()<<'\n';
   for(const auto& [id,v]:orders)std::cout<<id<<' '<<(v.side==OrderSide::buy?'B':'S')<<' '<<v.shares_qty<<' '<<v.price_ticks<<'\n';
 }
};
int main(int argc,char** argv)try{
#ifdef _WIN32
 require(_setmode(_fileno(stdout),_O_BINARY)!=-1);
#endif
 std::ios::sync_with_stdio(false);std::cin.tie(nullptr);
 require(argc==4||argc==5);
 const N after=argc==5?parse_number(argv[4]):0;
 N resumed=0;
 const N start=parse_number(argv[2]),end=parse_number(argv[3]);
 require(start<end&&end<=57600000000000ULL);
 std::map<unsigned,Stock> stocks;
 std::vector<Wire> picked;
 struct Result{std::vector<Wire> events; N cursor=0;};
 std::vector<std::future<Result>> workers;
 unsigned num;
 require(bool(std::cin>>num)&&num>0&&num<=3);
 while(num--){
   unsigned loc,count;
   std::string name;
   require(bool(std::cin>>loc>>name>>count)&&loc&&loc<=65535&&name.size()<=8);
   auto [it,ok]=stocks.try_emplace(loc,loc,name);
   require(ok);auto& s=it->second;
   std::string line,records;
   std::getline(std::cin,line);
   require(line.empty());
   for(unsigned i=0;i<count;i++){
     require(bool(std::getline(std::cin,line)));
     records+=line+'\n';
   }
   workers.push_back(std::async(std::launch::async,[&,loc,count,records=std::move(records)]() mutable {
   std::istringstream input(records);
   Result result;
   auto& picked=result.events;
   auto& resumed=result.cursor;
 std::ifstream file(argv[1],std::ios::binary);
 auto ctx=std::unique_ptr<ZSTD_DCtx,decltype(&ZSTD_freeDCtx)>(ZSTD_createDCtx(),ZSTD_freeDCtx);
 require(bool(ctx));
 std::array<unsigned char,65536> packed,buf;
   while(count--){
    N off,first,last;
    unsigned len,plain;
    std::string hash;
    require(bool(input>>off>>len>>plain>>first>>last>>hash));
    require(len&&len<=packed.size()&&plain&&plain<=buf.size()&&hash.size()==64);
    if(s.fetched>=30000||first>=end)continue;
    require(bool(file.seekg(off).read((char*)packed.data(),len)));
    unsigned char pin[32];
#ifdef TT_OPENSSL
    require(SHA256(packed.data(),len,pin)!=nullptr);
#else
    require(CC_SHA256(packed.data(),len,pin)!=nullptr);
#endif
    const char* hex="0123456789abcdef";
    for(int i=0;i<32;i++)require(hash[i*2]==hex[pin[i]/16]&&hash[i*2+1]==hex[pin[i]%16]);
    require(ZSTD_decompressDCtx(ctx.get(),buf.data(),plain,packed.data(),len)==plain);
    unsigned p=0;
    auto integer=[&](){
      N n=0;
      for(int shift=0;shift<56;shift+=7){
        require(p<plain);
        unsigned b=buf[p++];
        n|=N(b&127)<<shift;
        if(b<128)return n;
      }
      throw std::runtime_error("invalid integer");
    };
    N seq=0,t=0;
    while(p<plain){
      bool initial=p==0;
      seq+=integer();t+=integer();
      require(t>=s.t&&seq>s.seq&&seq<=UINT32_MAX&&t<=last&&(!initial||t==first));
      require(p<plain);
      Wire w{};
      w.size=buf[p++];w.loc=loc;w.seq=seq;w.time=t;
      require(w.size>=11&&w.size<=64&&p+w.size-8<=plain);
      w.raw[0]=std::byte(buf[p++]); w.raw[1]=std::byte(loc>>8);w.raw[2]=std::byte(loc);
      w.raw[3]=std::byte(buf[p++]);w.raw[4]=std::byte(buf[p++]);
      for(int k=0;k<6;k++)w.raw[10-k]=std::byte(t>>(8*k));
      std::memcpy(w.raw.data()+11,buf.data()+p,w.size-11);p+=w.size-11;
      if(after&&seq==after){require(t>=start&&t<end);resumed=t;}
      if(t<start||seq<=after)s.apply(w);
      else if(t<end&&s.fetched<30000){picked.push_back(w);++s.fetched;}
      s.t=t;s.seq=seq;
    }
    require(t==last);
   }
   std::string line_unused;require(!(input>>line_unused));
   return result;
   }));
 }
 for(auto& worker:workers){
   auto result=worker.get();
   if(result.cursor){require(!resumed);resumed=result.cursor;}
   if(workers.size()==1)picked=std::move(result.events);
   else picked.insert(picked.end(),result.events.begin(),result.events.end());
 }
 std::string trailing;require(!(std::cin>>trailing));
 std::sort(picked.begin(),picked.end(),[](auto& a,auto& b){return a.seq<b.seq;});
 if(picked.size()>30000)picked.resize(30000);
 require(!after||resumed);
 if(after)std::cout<<resumed<<'\n';
 N seq=after,t=after?resumed:start;
 for(auto& [loc,s]:stocks)s.write();
 bool jobs=false;
 for(auto& w:picked){
   require(w.seq>seq&&w.time>=t);
   seq=w.seq;t=w.time;
   jobs|=stocks.at(w.loc).apply(w);
 }
 if(!jobs)return 3;
 for(auto& [loc,s]:stocks)s.write();
 std::cout<<picked.size()<<'\n';
 for(auto& w:picked){
   std::cout<<w.seq<<'\n';
   std::cout.put(0).put(char(w.size)).write((char*)w.raw.data(),w.size);
 }
 std::cout.flush();require(bool(std::cout));
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}

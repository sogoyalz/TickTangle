#include "ticktangle/session_inventory.hpp"
#include <CommonCrypto/CommonDigest.h>
#include <zstd.h>
#include <array>
#include <iostream>
#include <fstream>
#include <filesystem>
#include <vector>
#include <memory>
#include <stdexcept>
using namespace ticktangle;
using N=uint64_t;
constexpr N OPEN=34200ULL*1000000000,CLOSE=57600ULL*1000000000;
std::string hashBytes(const void* p,size_t n){
 unsigned char h[32]; CC_SHA256(p,n,h);std::string s;
 for(auto x:h){s+="0123456789abcdef"[x/16];s+="0123456789abcdef"[x%16];}return s;
}
struct Stock{
 std::string name;
 std::vector<unsigned char> data;
 unsigned loc=0;
 N time=0,seq=0,first=0;
 std::array<unsigned,390> activity{};
 void put(N x){while(x>=128){data.push_back(128|(x&127));x>>=7;}data.push_back(x);}
};
int main(int argc,char**argv)try{
 if(argc!=3)return 2;
 std::ios::sync_with_stdio(false);
 std::vector<Stock> stocks(65536);
 std::ofstream blocks("blocks.bin",std::ios::binary),table("blocks.tsv"),counts("activity.tsv");
 if(!blocks||!table||!counts)throw std::runtime_error("open");
 std::vector<unsigned char> buf(ZSTD_compressBound(32864));
 auto ctx=std::unique_ptr<ZSTD_CCtx,decltype(&ZSTD_freeCCtx)>(ZSTD_createCCtx(),ZSTD_freeCCtx);
 if(!ctx)throw std::bad_alloc();
 N offset=0,since=0;
 auto flush=[&](Stock& s){
   if(s.data.empty())return;
   auto n=ZSTD_compressCCtx(ctx.get(),buf.data(),buf.size(),s.data.data(),s.data.size(),1);
   if(ZSTD_isError(n))throw std::runtime_error("compress");
   blocks.write((char*)buf.data(),n);
   table<<s.loc<<'\t'<<s.name<<'\t'<<offset<<'\t'<<n<<'\t'<<s.data.size()<<'\t'<<s.first<<'\t'<<s.time<<'\t'<<hashBytes(buf.data(),n)<<'\n';
   if(!blocks||!table)throw std::runtime_error("write");
   offset+=n;
   if(offset-since>256*1024*1024){
     if(std::filesystem::space(".").available<(60ULL<<30))throw std::runtime_error("disk reserve");
     since=offset;
   }
   s.data.clear();s.time=s.seq=0;
 };
 N last=0,a=0,b=0;
 bool market=false;
 auto inv=read_session_archive(std::cin,[&](auto ordinal,auto h,auto body,const auto& reg,const auto& delta){
   if(ordinal%100000000==0)std::cerr<<ordinal<<" frames "<<offset<<" bytes\n";
   auto t=h.timestamp_ns;
   if(t<last)throw std::runtime_error("order");
   last=t;
   auto type=h.message_type;
   if(type=='S'){
     if(char(body[11])=='Q'){a=t;market=true;}
     if(char(body[11])=='M'){b=t;market=false;}
   }
   auto& s=stocks[h.stock_locate];
   if(type=='R'){
     s.loc=h.stock_locate;
     s.name=reg.resolve(s.loc)->padded_symbol;
     s.name.erase(s.name.find_last_not_of(' ')+1);
   }
   if(!(delta||type=='H'||type=='h'||type=='P'||type=='Q'))return;
   if(!s.loc)throw std::runtime_error("unregistered");
   if(t>=CLOSE||b)return;
   if(market&&t>=OPEN&&delta)++s.activity[(t-OPEN)/60000000000ULL];
   if(s.data.empty())s.first=t;
   s.put(ordinal-s.seq);s.put(t-s.time);
   s.seq=ordinal;s.time=t;
   s.data.push_back(body.size());s.data.push_back(type);
   s.data.push_back((unsigned char)body[3]);s.data.push_back((unsigned char)body[4]);
   auto p=(const unsigned char*)body.data();
   s.data.insert(s.data.end(),p+11,p+body.size());
   if(s.data.size()>=32768)flush(s);
 },MarketHoursRequirement::required);
 if(!a||a>=b||inv.total_messages!=std::stoull(argv[1])||inv.displayed_deltas!=std::stoull(argv[2]))throw std::runtime_error("counts");
 for(auto& s:stocks)if(s.loc){
   flush(s); counts<<s.name;
   for(auto n:s.activity)counts<<'\t'<<n;
   counts<<'\n';
 }
 blocks.close();counts.close();table.close();
 if(!blocks||!counts||!table)throw std::runtime_error("flush");
 std::cerr<<"validated "<<inv.total_messages<<" "<<inv.displayed_deltas<<" "<<a<<" "<<b<<"\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}

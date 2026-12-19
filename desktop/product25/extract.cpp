#include <vector>
#include "ticktangle/session_inventory.hpp"
#include "ticktangle/order_book.hpp"
#include <array>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
using namespace ticktangle;
using N=std::uint64_t;
constexpr N sec=1000000000,open=34200*sec,close_time=57600*sec;
struct Stat{N updates=0,prints=0,volume=0,o=0,h=0,l=0,c=0;};
struct Stock{
    std::string name;
    OrderBook book;
    char state='H',halt='T';
    std::array<Stat,390> minutes{};
    Stock(std::string n,unsigned loc):name(n),book(loc){}
};
int main(int argc,char** argv) try{
    std::ios::sync_with_stdio(false);
    if(argc!=3)return 2;
    std::vector<std::array<unsigned,390>> counts(65536);
    std::map<unsigned,std::string> symbols;
    std::array<N,390> totals{};
    const std::set<std::string> targets{"AAPL","MSFT","NVDA"};
    std::map<unsigned,Stock> stocks;
    std::array<bool,65536> selected{};
    constexpr N anchors[]={34260*sec,43200*sec,57300*sec};
    std::ofstream snaps("books.tsv"),index("index.tsv"),raw("clips.bin",std::ios::binary),stats("minutes.tsv");
    auto snapshot=[&](unsigned k,char edge){
        if(stocks.size()!=3)throw std::runtime_error("missing directory");
        for(auto& [loc,s]:stocks){
            snaps<<k<<' '<<edge<<' '<<loc<<' '<<s.name<<' '<<s.state<<' '<<s.halt<<' '<<s.book.orders().size()<<'\n';
            for(auto& [id,v]:s.book.orders())
                snaps<<id<<' '<<(v.side==OrderSide::buy?'B':'S')<<' '<<v.shares_qty<<' '<<v.price_ticks<<'\n';
        }
    };
    N last=0,opening=0,closing=0;
    int window=0,n=0;
    bool active=false,market=false;
    auto inv=read_session_archive(std::cin,[&](auto ordinal,auto h,auto body,const auto& reg,const auto& delta){
        if(ordinal%100000000==0)std::cerr<<ordinal<<" frames\n";
        if(h.timestamp_ns<last)throw std::runtime_error("clock");
        last=h.timestamp_ns;
        auto loc=h.stock_locate;
        char type=h.message_type;
        auto ch=[&](int i){return char(body[i]);};
        auto u32=[&](int i){N x=0;for(int j=i;j<i+4;++j)x=x*256+std::to_integer<unsigned>(body[j]);return x;};
        if(type=='S'){
            if(ch(11)=='Q'){market=true;opening=last;}
            if(ch(11)=='M'){market=false;closing=last;}
        }
        if(type=='R'){
            auto name=reg.resolve(loc)->padded_symbol;
            name.erase(name.find_last_not_of(' ')+1);
            symbols.emplace(loc,name);
            if(targets.contains(name)){selected[loc]=true;stocks.try_emplace(loc,name,loc);}
        }
        bool regular=market && last>=open && last<close_time;
        auto minute=regular?(last-open)/(60*sec):0;
        if(delta&&regular){++totals[minute];++counts[loc][minute];}
        if(window<3 && last>=anchors[window]){
            if(!active){snapshot(window,'B');active=true;n=0;}
            if(last>=anchors[window]+30*sec||n>=30000){
                if(!n)throw std::runtime_error("empty clip");
                snapshot(window,'E');active=false;++window;
            }
        }
        if(!selected[loc])return;
        auto& s=stocks.at(loc);
        if(active&&(delta||type=='H'||type=='h'||type=='Q'||type=='P')){
            if(!regular)throw std::runtime_error("outside regular hours");
            index<<window<<' '<<ordinal<<' '<<body.size()<<'\n';
            raw.put(char(body.size()>>8)).put(char(body.size()));
            raw.write(reinterpret_cast<const char*>(body.data()),body.size());
            ++n;
        }
        if(type=='H')s.state=ch(19);
        if(type=='h'&&ch(19)=='Q')s.halt=ch(20);
        if(regular){
            auto& r=s.minutes[minute];
            if(delta)++r.updates;
            if(type=='P'||type=='E'||(type=='C'&&ch(31)=='Y')){
                N price=0;
                if(type=='E'){
                    N id=(u32(11)<<32)|u32(15);
                    price=s.book.orders().at(id).price_ticks;
                }else price=u32(32);
                if(!r.prints)r.o=r.h=r.l=price;
                ++r.prints;r.volume+=u32(type=='P'?20:19);r.c=price;
                r.h=std::max(r.h,price);r.l=std::min(r.l,price);
            }
        }
        if(delta)s.book.apply(*delta);
    },MarketHoursRequirement::required);
    if(window!=3||opening>=closing||!opening||inv.total_messages!=std::stoull(argv[1])||inv.displayed_deltas!=std::stoull(argv[2]))
        throw std::runtime_error("incomplete inventory");
    for(int i=0;i<390;++i)for(auto& [loc,s]:stocks){
        auto r=s.minutes[i];
        stats<<i<<' '<<totals[i]<<' '<<s.name<<' '<<r.updates<<' '<<r.prints<<' '<<r.volume
             <<' '<<r.o<<' '<<r.h<<' '<<r.l<<' '<<r.c<<'\n';
    }
    std::ofstream activity("activity.tsv");
    for(auto &[loc,name]:symbols){
        activity<<name;
        for(auto value:counts[loc])activity<<'\t'<<value;
        activity<<'\n';
    }
    activity.close();
    if(!activity)throw std::runtime_error("activity write");
    snaps.close();index.close();raw.close();stats.close();
    if(!snaps||!raw||!index||!stats)throw std::runtime_error("write failed");
    std::cerr<<"validated "<<inv.total_messages<<" "<<inv.displayed_deltas<<" "<<opening<<" "<<closing<<"\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}

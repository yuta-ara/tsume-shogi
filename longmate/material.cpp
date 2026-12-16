// Stage 1. Shidare supplies exact mating lines. No uniqueness or material tests.
#include "tsume_dfpn.h"
#include <iostream>
#include <sstream>
#include <set>
#include <chrono>
#include <algorithm>
using namespace shogi;
using namespace std;
using Engine = TsumeDfpnSearch;
using Clock = chrono::steady_clock;
constexpr auto A=Color::Black, D=Color::White;

struct Trace {
    Engine engine{Engine::TableLimits::for_memory_mb(128)};
    atomic_bool stop{false};
    long long nodes, cap;
    int left, missed;
    Clock::time_point deadline;
    set<string> expanded;
    vector<string> lines;

    // Return one whole line, including defenses. Unknown is never a disproof.
    string solve(const Position &p, int bound, vector<Move> &out) {
        auto ms=chrono::duration_cast<chrono::milliseconds>(deadline-Clock::now()).count();
        if(ms<=0 || nodes>=cap) return "unknown";
        Engine::SearchOptions opt;
        opt.keep_conclusions_across_solves=true;
        engine.set_search_options(opt);
        engine.set_node_limit(cap-nodes);
        auto r=engine.solve_line(p,A,bound,int(ms),stop);
        nodes+=r.nodes;
        if(r.status==Engine::Status::NoMate) return "no_mate";
        if(r.status==Engine::Status::TooLong) return "too_long";
        if(r.status!=Engine::Status::Mate || !r.exact || r.plies!=int(r.line.size())) return "unknown";
        out=std::move(r.line);
        return "mate";
    }
    // Each edge replaces the parent suffix starting at the given absolute ply.
    void trace(Position p,const vector<Move>& pv,int parent,int at,int depth) {
        int id=int(lines.size());
        ostringstream line;
        line<<parent<<' '<<at;
        for(auto m:pv) line<<' '<<p.move_to_usi(m);
        lines.push_back(line.str());
        if(!depth) return;
        for(size_t j=0;j<pv.size() && left>0 && nodes<cap;++j) {
            auto chosen=pv[j];
            if(expanded.insert(p.to_sfen_without_ply()).second) {
                auto moves=p.side_to_move()==A?p.generate_checking_moves():p.generate_legal_moves();
                for(auto m:moves) {
                    if(m==chosen) continue;
                    if(!left || nodes>=cap || Clock::now()>=deadline) return;
                    Position child=p;
                    if(!child.do_move(m)) throw runtime_error("invalid branch");
                    vector<Move> tail;
                    string result=solve(child,Engine::kNoPlyLimit,tail);
                    if(result=="unknown") ++missed;
                    if(result!="mate") continue;
                    --left;
                    // Include the divergent move but start further branching AFTER it.
                    tail.insert(tail.begin(),m);
                    trace(p,tail,id,at+int(j),depth-1);
                }
            }
            if(!p.do_move(chosen)) throw runtime_error("invalid PV");
        }
    }
    void run(string input) {
        istringstream in(input);
        string s;
        int n,ms,depth;
        if(!(in>>n>>cap>>ms>>left>>depth)) throw runtime_error("invalid request");
        getline(in>>ws,s);
        nodes=missed=0;
        expanded.clear();
        lines.clear();
        deadline=Clock::now()+chrono::milliseconds(ms);
        Position p;
        vector<Move> pv;
        string status="invalid";
        if(p.set_sfen(s,true) && p.side_to_move()==A && p.find_king(D)>=0 && !p.is_in_check(D)) {
            status=solve(p,n,pv);
            if(status=="mate") trace(p,pv,-1,0,depth);
        }
        cout<<status<<' '<<nodes<<' '<<missed;
        for(const auto &line:lines) cout<<'|'<<line;
        cout<<endl;
    }
};
int main() {
    Trace t;
    string line;
    while(getline(cin,line)) t.run(line);
}

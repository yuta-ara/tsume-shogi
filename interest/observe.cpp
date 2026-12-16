// Shidare adapter. L reads a PV using legal moves only. D probes selected branches.
// No mate solver or scoring policy is implemented here.
#include "tsume_dfpn.h"
#include <iostream>
#include <sstream>
#include <algorithm>
#include <map>
using namespace std;
using namespace shogi;
using Engine=TsumeDfpnSearch;
using Status=Engine::Status;
constexpr auto A=Color::Black,D=Color::White;
const auto KING=PieceType::King;
int budget, horizon;
atomic_bool stopped{false};
Engine engine{Engine::TableLimits::for_memory_mb(64)};

void squares(Bitboard b){
    cout<<"[";
    while(b.any()){ cout<<b.pop_lsb(); if(b.any()) cout<<","; }
    cout<<"]";
}
vector<Move> defenses(Position p){
    p.set_side_to_move(D);
    return p.generate_legal_moves(false,true);
}
void flights(const vector<Move>& moves){
    bool first=true; cout<<"[";
    for(auto m:moves)if(m.piece==KING){ if(!first)cout<<","; cout<<m.to; first=false; }
    cout<<"]";
}
void play(Position& p, Move m){
    if(!p.is_legal_move(m)||!p.do_move(m))throw runtime_error("illegal transition");
}
Move parse(const Position& p,const string& text){
    auto m=p.parse_usi_move(text);
    if(!m)throw runtime_error("invalid USI "+text+" at "+p.to_sfen());
    return *m;
}
void observe(const Position& p,Move m,const Position& q){
    int king=q.find_king(D);
    auto replies=q.generate_legal_moves();
    auto checks=p.generate_checking_moves();
    cout<<"["<<king<<",";
    flights(defenses(p));cout<<",";
    flights(replies);cout<<","<<replies.size()<<",[";
    bool first=true;
    for(auto c:checks){
        if(!first)cout<<",";
        first=false;
        Position next=p;
        next.do_move(c);
        int exits=0;
        for(auto r:defenses(next))exits+=r.piece==KING;
        cout<<"[\""<<p.move_to_usi(c)<<"\","<<abs(p.piece_at(c.to))<<","<<exits<<"]";
    }
    cout<<"],[";
    auto attackers=q.attackers_to(king,A);
    first=true;
    while(attackers.any()){
        int sq=attackers.pop_lsb();
        if(!first)cout<<",";
        first=false;
        cout<<"["<<sq<<",";
        squares(q.attackers_to(sq,A));
        cout<<"]";
    }
    // Remove the old king for x-rays at adjacent escape squares.
    Position bare=q;
    bare.set_piece(king,D,PieceType::Empty);
    cout<<"],[";
    first=true;
    auto area=q.step_attacks_from(king,KING,D);
    while(area.any()){
        int t=area.pop_lsb();
        if(q.piece_at(t) && piece_color(q.piece_at(t))==D) continue;
        auto guards=bare.attackers_to(t,A);
        if(!guards.any())continue;
        if(!first)cout<<",";
        first=false;
        cout<<"["<<t<<","; squares(guards);cout<<"]";
    }
    cout<<"]]";
}
Engine::Result probe(const Position& p,int limit,bool exact){
    // Isolate requests to make results independent of worker assignment / cache order.
    Engine::SearchOptions o;
    o.keep_conclusions_across_solves=false;
    o.verify_min_length=exact;
    engine.set_search_options(o);
    engine.set_node_limit(budget);
    return engine.solve(p,A,limit,0,stopped);
}
string status(const Engine::Result& r){
    if(r.status==Status::Mate)return "mate";
    if(r.status==Status::NoMate)return "escape";
    if(r.status==Status::TooLong)return "outside";
    return r.nodes>=uint64_t(budget)?"budget":"unknown";
}
// One concrete refutation line. Follow a natural continuing check, then ask
// for a proven escape again. This is a witness, not a maximized depth.
void refute(Position p,string move,int remaining,string witness){
    cout<<"[\""<<move<<"\",[";
    string why="uncomputed";
    int count=0;
    while(count<horizon && !move.empty()){
        auto m=parse(p,move);
        play(p,m);
        if(!p.is_in_check(D))throw runtime_error("not a check");
        string reply;
        if(!count && witness!="-"){
            reply=witness;
            why="tree";
        }else{
            auto r=probe(p,remaining<0?Engine::kNoPlyLimit:max(0,remaining-1),false);
            why=status(r);
            if((why!="escape" && why!="outside")||!r.move.is_valid())break;
            reply=p.move_to_usi(r.move);
        }
        play(p,parse(p,reply));
        if(count++)cout<<",";
        cout<<"[\""<<move<<"\",\""<<reply<<"\",\""<<why<<"\"]";
        if(remaining>0 && (remaining-=2)<=0){why="deadline";break;}
        auto checks=p.generate_checking_moves();
        if(checks.empty()){why="no_check";break;}
        auto value=[&](Move c){return 4*bool(p.piece_at(c.to))+2*c.promote+int(!c.drop);};
        auto best=max_element(checks.begin(),checks.end(),[&](Move a,Move b){
            if(value(a)!=value(b))return value(a)<value(b);
            return p.move_to_usi(a)>p.move_to_usi(b);});
        move=p.move_to_usi(*best);
        why="horizon";
    }
    cout<<"],\""<<why<<"\"]";
}
void deepen(const Position& p,const Position& q,int n,istringstream& in){
    string lure,witness,promotion,principal;
    int full;
    if(!(in>>lure>>witness>>promotion>>principal>>full))throw runtime_error("bad request");
    cout<<"[";
    if(lure!="-")refute(p,lure,full?-1:n,witness);
    else cout<<"null";
    cout<<",";
    if(promotion!="-" && promotion!=lure)refute(p,promotion,full?-1:n,"-");
    else cout<<"null";
    cout<<",[";
    bool first=true;
    for(auto r:q.generate_legal_moves()){
        string s=q.move_to_usi(r);
        if(s==principal)continue;
        Position child=q;play(child,r);
        auto result=probe(child,n-2,true);
        string why=status(result);
        if(why=="mate" && !result.exact)why=result.nodes>=uint64_t(budget)?"budget":"unknown";
        if(!first)cout<<",";
        first=false;
        cout<<"[\""<<s<<"\",\""<<why<<"\","<<(why=="mate"?result.plies:-1)<<"]";
    }
    cout<<"]]";
}
void run(string input){
    istringstream in(input);
    char mode;
    int n;
    string a,b,c,d;
    if(!(in>>mode>>budget>>horizon>>n>>a>>b>>c>>d))throw runtime_error("bad input");
    Position p;
    if(!p.set_sfen(a+" "+b+" "+c+" "+d,true)||p.side_to_move()!=A)throw runtime_error("bad SFEN");
    vector<string> pv(n);
    for(auto& m:pv)in>>m;
    cout<<"[";
    for(int i=0;i<n;i+=2){
        auto m=parse(p,pv[i]);
        Position q=p;
        play(q,m);
        if(!q.is_in_check(D))throw runtime_error("PV not checking");
        if(i)cout<<",";
        if(mode=='L')observe(p,m,q);
        else deepen(p,q,n-i,in);
        if(i+1<n)play(q,parse(q,pv[i+1]));
        else if(q.has_legal_move())throw runtime_error("PV not mate");
        p=q;
    }
    cout<<"]"<<endl;
}
int main(){
    string line;
    while(getline(cin,line)){
        try{run(line);}catch(const exception& e){cerr<<e.what()<<endl;return 1;}
    }
}

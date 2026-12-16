// Native adapter for Shidare. All move generation, legality and search are library calls.
#include "tsume_dfpn.h"
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <algorithm>
#include <chrono>
#include <set>
using namespace shogi;
using namespace std;
using Engine = TsumeDfpnSearch;
using Status = Engine::Status;
using Clock = chrono::steady_clock;
constexpr auto A = Color::Black, D = Color::White;
struct Unknown {};
struct Reject { string reason; };
struct Check {
    Engine engine{Engine::TableLimits::for_memory_mb(128)};
    atomic_bool stop{false};
    long long nodes=0, cap=0;
    int cuts=0, ties=0;
    Clock::time_point deadline;
    Engine::Result solve(const Position& p, int bound, bool exact=true) {
        int ms=chrono::duration_cast<chrono::milliseconds>(deadline-Clock::now()).count();
        if(ms<=0 || nodes>=cap) throw Unknown{};
        Engine::SearchOptions o;
        o.keep_conclusions_across_solves=true;
        o.verify_min_length=exact;
        engine.set_search_options(o);
        engine.set_node_limit(cap-nodes);
        auto r=engine.solve(p,A,bound,ms,stop);
        nodes+=r.nodes;
        if(r.status==Status::Unknown || r.status==Status::Cancelled ||
           (exact && r.status==Status::Mate && !r.exact)) throw Unknown{};
        return r;
    }
    // Only equal longest defenses are principal. Every shorter defense must
    // still be proved to mate. Other attacking checks are tested without a horizon.
    string principal(const Position& p,int n,const Move& best) {
        auto checks=p.generate_checking_moves();
        if(find(checks.begin(),checks.end(),best)==checks.end()) throw Unknown{};
        for(auto m:checks) if(m!=best) {
            Position q=p;
            if(!q.do_move(m)) throw Unknown{};
            auto alt=q.has_legal_move()?solve(q,Engine::kNoPlyLimit,false).status:Status::Mate;
            if(alt!=Status::NoMate && alt!=Status::Mate) throw Unknown{};
            if(alt==Status::Mate)
                throw Reject{n==1?"alternate_final":"alternate_attack"};
        }
        Position q=p;
        if(!q.do_move(best) || !q.is_in_check(D)) throw Unknown{};
        auto replies=q.generate_legal_moves();
        string line=p.move_to_usi(best);
        if(n==1) {
            if(!replies.empty()) throw Unknown{};
            if(!q.hand(A).empty()) throw Reject{"surplus"};
            return line;
        }
        int longest=0;
        for(auto m:replies) {
            Position child=q;
            if(!child.do_move(m)) throw Unknown{};
            auto r=solve(child,n-2);
            if(r.status!=Status::Mate || r.plies>n-2) throw Unknown{};
            if(r.plies<n-2) continue;
            string tail=principal(child,n-2,r.move);
            if(++longest==1) line+=" "+q.move_to_usi(m)+" "+tail;
            else ++ties;
        }
        if(!longest) throw Unknown{};
        return line;
    }
    string verify(const Position& p,int n) {
        if(p.is_in_check(D)) throw Reject{"initial_check"};
        auto r=solve(p,n);
        if(r.status==Status::NoMate) throw Reject{"no_mate"};
        if(r.status==Status::TooLong) throw Reject{"too_long"};
        if(r.plies!=n) throw Reject{"shorter"};
        return principal(p,n,r.move);
    }
    void minimal(const Position& p,int n) {
        for(int i=-7;i<81;i++) {
            auto t=i<0?PieceType(-i):unpromote(piece_type(p.piece_at(i)));
            if(t==PieceType::Empty || t==PieceType::King || (i<0&&!p.hand_count(A,t))) continue;
            Position q=p;
            if(i<0) q.set_hand_count(A,t,q.hand_count(A,t)-1);
            else q.set_piece(i,A,PieceType::Empty);
            if(!q.set_hand_count(D,t,q.hand_count(D,t)+1)) throw Unknown{};
            ++cuts;
            try { verify(q,n); }
            catch(const Reject&) { continue; }
            throw Reject{"removable"};
        }
    }
    void run(string input) {
        istringstream in(input);
        int n,ms;
        string s;
        if(!(in>>n>>cap>>ms)) throw runtime_error("bad request");
        getline(in>>ws,s);
        auto start=Clock::now();
        deadline=start+chrono::milliseconds(ms);
        nodes=cuts=ties=0;
        string reason="accepted",line,stage="proof";
        try {
            Position p;
            if(n<1||n%2==0||!p.set_sfen(s,true)||p.side_to_move()!=A||p.find_king(D)<0)
                throw Reject{"invalid"};
            line=verify(p,n);
            stage="removal";
            int mainTies=ties;
            minimal(p,n);
            ties=mainTies;
        } catch(const Reject& e) {reason=e.reason;}
          catch(const Unknown&) {reason="unknown_"+stage;}
        cout<<reason<<" "<<nodes<<" "<<cuts<<" "<<ties<<" "
            <<chrono::duration_cast<chrono::microseconds>(Clock::now()-start).count()
            <<" "<<(reason=="accepted"?line:"")<<endl;
    }
};
int main(){
    Check c;
    string line;
    while(getline(cin,line)) c.run(line);
}

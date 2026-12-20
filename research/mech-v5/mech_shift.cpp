// V4-fast standalone (incremental modular screening and cached phase survivors).
// Reference algorithm remains unchanged.
// V4 standalone target-tail experimental Hunter. g++ -O3 -std=c++17 mech.cpp -lgmpxx -lgmp -o mech
#include <gmpxx.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <csignal>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <tuple>
#include <numeric>
#include <random>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
using namespace std;
using U=unsigned long long; using LD=long double;
volatile sig_atomic_t stopping=0;
void stop_signal(int){stopping=1;}
double cpu(){timespec t;clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t);return t.tv_sec+t.tv_nsec*1e-9;}
vector<int> primes(int z){vector<uint8_t>a(z+1,1);a[0]=a[1]=0;for(int p=2;(long long)p*p<=z;p++)if(a[p])for(int i=p*p;i<=z;i+=p)a[i]=0;vector<int>r;for(int i=2;i<=z;i++)if(a[i])r.push_back(i);return r;}
// Integration-preserving deterministic verification sieve.
// For odd p, q=floor(x*floor(2^64/p)/2^64) is at most one below floor(x/p).
// Correct one underestimated quotient by a single conditional subtraction.
inline U rem_fast(U x,U p,U recip){U q=((__uint128_t)x*recip)>>64;U r=x-q*p;return r>=p?r-p:r;}
struct PrimeInfo{
 int p,r,wmod;U shoup;
 // A fixed-multiplier quotient approximation works for every uint64 m:
 // 0 <= floor(m*r/p)-floor(m*floor(r*2^64/p)/2^64) <= 1.
 // The unsigned wrapped subtraction is exact because the true residual is <2p.
 PrimeInfo(int p,int r,int W):p(p),r(r),wmod(W%p),shoup(((__uint128_t)r<<64)/p){}
 int start(U m)const{U q=((__uint128_t)m*shoup)>>64;U v=m*U(r)-q*U(p);if(v>=U(p))v-=p;int k=wmod-int(v);return k<0?k+p:k;}
};
struct Sieve {
 int P,Zs,Zd,Zv,W; U d; mpz_class B=1; LD lnB,dP=1,dS=1,dD=1;
 vector<int>rp,rr,ps,rs;vector<PrimeInfo> pinfo; vector<uint8_t>base,phasebase;
 vector<int> phaseL,phaseR,sh_start,sh_step; U cursor=0; bool initialized=false;
 Sieve(int P,U d,U mhi,int Zs,int Zd,int Zv,LD Tmax):P(P),Zs(Zs),Zd(Zd),Zv(Zv),d(d){
  auto pp=primes(Zv);
  for(int p:pp){if(p<=P){B*=p;dP*=1-1.L/p;}if(p<=Zs)dS*=1-1.L/p;if(p<=Zd)dD*=1-1.L/p;}
  if(!mpz_divisible_ui_p(B.get_mpz_t(),(unsigned long)d))throw runtime_error("d must divide P# (squarefree release divisor)");
  B/=(unsigned long)d;if(B<=1)throw runtime_error("P#/d must exceed 1");
  signed long exp;double frac=mpz_get_d_2exp(&exp,B.get_mpz_t());lnB=logl(frac)+exp*logl(2);
  LD ww=1.25L*Tmax*(lnB+logl(mhi))+16;if(ww>5000000)throw runtime_error("window too large");W=ceil(ww);
  base.assign(2*W+1,1);
  for(int p:pp){int r=mpz_fdiv_ui(B.get_mpz_t(),p);if(!r){for(int k=W%p;k<=2*W;k+=p)base[k]=0;}
   else if(p<=P){rp.push_back(p);rr.push_back(r);}
   else{ps.push_back(p);rs.push_back(r);pinfo.emplace_back(p,r,W);}
  }
  base[W]=0;phasebase=base;
 }
 void strike(vector<uint8_t>&a,U m,const vector<int>&pr,const vector<int>&rema,int bound)const{
  for(size_t i=0;i<pr.size()&&pr[i]<=bound;i++){int p=pr[i],r=((m%p)*(U)rema[i])%p;for(int k=(W%p+p-r)%p;k<=2*W;k+=p)a[k]=0;}
 }
 pair<vector<int>,vector<int>> offsets(const vector<uint8_t>&a) const {
  vector<int>L,R;L.reserve(W/8);R.reserve(W/8);
  for(int k=1;k<=W;k++){if(a[W-k])L.push_back(k);if(a[W+k])R.push_back(k);}return {move(L),move(R)};
 }
 pair<vector<int>,vector<int>> phase_scan(U phase) const {auto a=base;strike(a,phase,rp,rr,P);return offsets(a);}
 void set_phase(U phase){
  phasebase=base;strike(phasebase,phase,rp,rr,P);
  auto v=offsets(phasebase);phaseL=move(v.first);phaseR=move(v.second);
  sh_start.clear();sh_step.clear();initialized=false;
  for(size_t j=0;j<ps.size()&&ps[j]<=Zs;j++){int p=ps[j]; sh_start.push_back(0); sh_step.push_back((d%p*U(rs[j]))%p);}
 }
 pair<vector<int>,vector<int>> phase_offsets(const vector<uint8_t>&a) const {
  vector<int>L,R;L.reserve(phaseL.size());R.reserve(phaseR.size());
  for(int h:phaseL)if(a[W-h])L.push_back(h);
  for(int h:phaseR)if(a[W+h])R.push_back(h);
  return {move(L),move(R)};
 }
 pair<vector<int>,vector<int>> scan(U m,int z) const {
  auto a=phasebase;
  for(auto &p:pinfo){if(p.p>z)break;for(int k=p.start(m);k<=2*W;k+=p.p)a[k]=0;}
  return phase_offsets(a);
 }
 // Apply new deterministic composites to previously retained exact offset lists.
 // Original probability score and continuation threshold stay frozen.
 pair<vector<int>,vector<int>> verify_lists(U m,const vector<int>&L,const vector<int>&R,int shift=0) const {
  vector<uint8_t>a(2*W+1,1);
  auto it=upper_bound(pinfo.begin(),pinfo.end(),Zd,[](int z,const PrimeInfo&p){return z<p.p;});
  for(;it!=pinfo.end();it++)for(int k=it->start(m);k<=2*W;k+=it->p)a[k]=0;
  vector<int>l,r;l.reserve(L.size());r.reserve(R.size());
  for(int h:L)if(a[W+shift-h])l.push_back(h);
  for(int h:R)if(a[W+shift+h])r.push_back(h);
  return {move(l),move(r)};
 }
 pair<vector<int>,vector<int>> scan_shallow(U m){
  if(!initialized||cursor!=m){
   for(size_t j=0;j<sh_start.size();j++){int p=ps[j];int r=(m%p*U(rs[j]))%p;sh_start[j]=(W%p+p-r)%p;}
   initialized=true;
  }
  auto a=phasebase;
  for(size_t j=0;j<sh_start.size();j++){
   int p=ps[j],k0=sh_start[j];for(int k=k0;k<=2*W;k+=p)a[k]=0;
   int v=k0-sh_step[j];sh_start[j]=v<0?v+p:v;
  }
  cursor=m+d;return phase_offsets(a);
 }
};
struct VirtualSplit{int shift=0;LD full=0;};
vector<int> positions(const vector<int>&L,const vector<int>&R){
 vector<int>x;x.reserve(L.size()+R.size());for(auto i=L.rbegin();i!=L.rend();++i)x.push_back(-*i);x.insert(x.end(),R.begin(),R.end());return x;
}
pair<vector<int>,vector<int>> shifted(const vector<int>&L,const vector<int>&R,int shift){
 auto x=positions(L,R);vector<int>a,b;a.reserve(L.size());b.reserve(R.size());
 for(int h:x){if(h<shift)a.push_back(shift-h);else if(h>shift)b.push_back(h-shift);else throw runtime_error("virtual center survived sieve");}
 reverse(a.begin(),a.end());return {move(a),move(b)};
}
struct Orientation {
 vector<LD> full,retained;int cut=0;LD expected=0;bool swap=false;
};
vector<LD> powers(size_t n,LD q){vector<LD>z(n+1,1);for(size_t i=1;i<z.size();i++)z[i]=z[i-1]*(1-q);return z;}
// Exact finite conditional-independent thinning, first prime on one side and opposite endpoint beyond target.
vector<LD> terms(const vector<int>&a,const vector<int>&b,const vector<LD>&z,LD q,int G) {
 vector<LD> t(a.size());int j=b.size();
 for(size_t i=0;i<a.size();i++){while(j>0&&a[i]+b[j-1]>=G)j--;t[i]=q*z[i]*(z[j]-z[b.size()]);}return t;
}
vector<LD> profiles(const vector<int>&a,const vector<int>&b,LD q,const vector<int>&G){
 auto z=powers(max(a.size(),b.size()),q);vector<LD>r;r.reserve(G.size());
 for(int g:G){size_t j=b.size();LD v=0;for(size_t i=0;i<a.size();i++){while(j>0&&a[i]+b[j-1]>=g)--j;v+=q*z[i]*(z[j]-z[b.size()]);}r.push_back(v);}
 return r;
}
// Exact finite Bernoulli model through every composite split, O(n) total.
// p(i,j) = q^2 u^(j-i-1) for nearest consecutive success endpoints i<j.
// At split k between x[k] and x[k+1], F(k)-F(k-1)=sum eligible j>k p(k,j)
// minus sum eligible i<k p(i,k). Both sums have closed geometric forms.
VirtualSplit best_virtual_split(const vector<int>&L,const vector<int>&R,LD q,int G,int cap){
 auto x=positions(L,R);int n=x.size();if(n<2)return {};
 auto z=powers(n,q);int j=1,h=-1;LD f=0,best=-1;int bshift=0;
 for(int k=0;k<n-1;k++){
  j=max(j,k+1);while(j<n&&x[j]-x[k]<G)++j;
  while(h+1<k&&x[k]-x[h+1]>=G)++h;
  if(j<n)f+=q*(z[j-k-1]-z[n-k-1]);
  if(h>=0)f-=q*(z[k-h-1]-z[k]);
  int lo=max(-cap,x[k]+1),hi=min(cap,x[k+1]-1);
  if(lo>hi)continue;
  // x[k] and x[k+1] are consecutive exact sieve survivors; every integer
  // strictly between was eliminated, so the selected shift is composite.
  int sh=max(lo,min(0,hi));
  if(f>best||(f==best&&(abs(sh)<abs(bshift)||(abs(sh)==abs(bshift)&&sh<bshift)))){best=f;bshift=sh;}
 }
 return {bshift,max(best,0.L)};
}
Orientation plan(const vector<int>&a,const vector<int>&b,LD q,const vector<int>&G,const vector<int>&active,LD loss,bool swap) {
 auto z=powers(max(a.size(),b.size()),q);Orientation r;r.swap=swap;
 vector<vector<LD>> all;for(int g:G){auto t=terms(a,b,z,q,g);r.full.push_back(accumulate(t.begin(),t.end(),0.L));all.push_back(move(t));}
 size_t cut=active.empty()?0:a.size();
 for(int g:active){LD sum=0;size_t k=0;for(;k<a.size();k++){if(sum+all[g][k]>loss*r.full[g])break;sum+=all[g][k];}cut=min(cut,k);}
 r.cut=cut;
 for(size_t i=0;i<G.size();i++){LD spent=accumulate(all[i].begin(),all[i].begin()+cut,0.L);r.retained.push_back(max(0.L,r.full[i]-spent));}
 r.expected=(1-z[a.size()])/q+(z[cut]-z[a.size()])*(1-z[b.size()])/q;
 return r;
}
LD objective(const vector<LD>&v,const vector<LD>&den,const string&policy){
 if(policy=="ordinary")return v.front();
 if(policy=="mix"){
  LD a=0,w=1,ws=0;for(size_t i=0;i<v.size();i++){a+=w*v[i]/max(den[i],1e-200L);ws+=w;w*=2;}return a/ws;
 }
 return v.back();
}
LD reward_per_test(const Orientation& p,const vector<LD>&den,const string&policy){return objective(p.retained,den,policy)/max(1e-30L,p.expected);}
vector<int> gap_thresholds(const vector<LD>&targets,LD ln){vector<int>g;for(LD t:targets)g.push_back(ceil(t*ln));return g;}
struct Choice {U m;vector<LD> shallow;LD score;int shshift=0;};
struct Deep {Choice c;vector<int>L,R;Orientation o;LD score;int shift=0;};
string joined(const vector<LD>&x){ostringstream o;o<<setprecision(14);for(size_t i=0;i<x.size();i++){if(i)o<<';';o<<x[i];}return o.str();}
void add(vector<LD>&x,const vector<LD>&y){for(size_t i=0;i<x.size();i++)x[i]+=y[i];}
vector<LD> parse_targets(const string&s){vector<LD>a;stringstream ss(s);string x;while(getline(ss,x,','))a.push_back(stold(x));if(a.empty()||a.size()>12||a.front()<1||a.back()>100||!is_sorted(a.begin(),a.end())||adjacent_find(a.begin(),a.end())!=a.end())throw runtime_error("targets must be strictly increasing, between 1 and 100, at most 12");return a;}
int main(int argc,char**argv){
 try{
  if(argc<15||argc>19){cerr<<"usage: mech P d m0 max_batches batch_size fraction z_shallow z_deep out.csv maxcpu maxloss targets policy seed [phase_samples] [fixed_phase|auto] [z_verify=zd] [shift_fraction=0]\n";return 1;}
  static_assert(sizeof(unsigned long)>=8,"requires 64-bit unsigned long");
  int P=stoi(argv[1]),batches=stoi(argv[4]),N=stoi(argv[5]),zs=stoi(argv[7]),zd=stoi(argv[8]);U d=stoull(argv[2]),m0=stoull(argv[3]),seed=stoull(argv[14]);
  LD frac=stold(argv[6]),maxcpu=stold(argv[10]),loss=stold(argv[11]);string out=argv[9],policy=argv[13];auto targets=parse_targets(argv[12]);int samples=argc>=16?stoi(argv[15]):128;string phase_arg=argc>=17?argv[16]:"auto";int zv=argc>=18?stoi(argv[17]):zd;LD shift_fraction=argc>=19?stold(argv[18]):0;
  if(P<3||d==0||m0<=1||batches<=0||N<=0||N>100000||!(frac>0&&frac<=1)||zs<P||zd<zs||zd>100000000||zv<zd||zv>100000000||!(maxcpu>0)||!(loss>=0&&loss<1)||samples<=0||samples>4096||
      !(policy=="tail"||policy=="mix"||policy=="ordinary"||policy=="random"))throw runtime_error("invalid bounds/policy");
  if(!(shift_fraction>=0&&shift_fraction<=.25L)|| (shift_fraction>0&&policy!="tail"))throw runtime_error("virtual shift requires tail policy and fraction in [0,.25]");
  unsigned __int128 mhi=(unsigned __int128)m0+((unsigned __int128)batches*N+2)*d;if(mhi>numeric_limits<U>::max())throw runtime_error("multiplier block overflows uint64");
  signal(SIGINT,stop_signal);signal(SIGTERM,stop_signal);double t0=cpu();auto expired=[&]{return stopping||cpu()-t0>=maxcpu;};
  Sieve s(P,d,(U)mhi,zs,zd,zv,targets.back());
  LD ln0=s.lnB+logl(m0);if(shift_fraction>0&&ln0<30)throw runtime_error("virtual shift requires large center");LD q0=1/(ln0*s.dP);if(!(q0>0&&q0<1))throw runtime_error("conditional thinning q not in (0,1)");
  auto G0=gap_thresholds(targets,ln0);mt19937_64 rng(seed),phase_rng(seed^0x9e3779b97f4a7c15ULL);
  vector<U> phases;
  if(phase_arg!="auto"){
   U v=stoull(phase_arg);if(v>=d||gcd(v,d)!=1)throw runtime_error("fixed phase must be coprime to d and <d");phases.push_back(v);
  }else if(d<=U(samples)){for(U r=0;r<d;r++)if(gcd(r,d)==1)phases.push_back(r);}
  else{
   set<U> selected;uniform_int_distribution<U> dist(0,d-1);
   for(int tr=0;tr<samples*256&&(int)selected.size()<samples;tr++){U r=dist(phase_rng);if(gcd(r,d)==1)selected.insert(r);}
   phases.assign(selected.begin(),selected.end());
  }
  if(phases.empty())throw runtime_error("no coprime phases sampled");
  U phase=phases.front();LD bestPhase=-1;vector<LD> phaseScores,bestPhaseVector;
  // Same target-40 phase design for all policies; fix phase explicitly for matched comparison.
  for(U r:phases){auto [L,R]=s.phase_scan(r);auto v=profiles(L,R,q0,G0);phaseScores.push_back(v.back());if(v.back()>bestPhase){bestPhase=v.back();phase=r;bestPhaseVector=v;}if(expired())break;}
  sort(phaseScores.begin(),phaseScores.end());s.set_phase(phase);
  U adjust=(phase>=m0%d)?(phase-m0%d):(d-(m0%d-phase));U ms=m0+adjust;
  ofstream rows(out),stats(out+".batches"),progress(out+".progress");
  if(!rows||!stats||!progress)throw runtime_error("cannot open outputs");
  rows<<setprecision(15)<<"P,d,m,phase,policy,targets,shallow_F,deep_F,retained_F,selection_score,expected_PRPs,first_side,cut,first_rank,left,right,gap,merit,actual_PRPs,verification_PRPs,status,shallow_shift,virtual_shift\n";
  stats<<setprecision(15)<<"batch,screened,deep_screened,tested,completed,prp,verify_prp,shallow_mass,deep_mass,selected_deep_mass,retained_mass,cpu_s,best_merit,next_m,finished_batch\n";
  progress<<setprecision(15)<<"config P "<<P<<" d "<<d<<" phase "<<phase<<" mstart "<<ms<<" W "<<s.W<<" targets "<<joined(targets)<<" policy "<<policy<<" phase_sampled "<<phaseScores.size()<<" best_phase_F "<<bestPhase<<" median_phase_F "<<phaseScores[phaseScores.size()/2]<<" maxcpu "<<maxcpu<<" loss "<<loss<<" seed "<<seed<<" max_batches "<<batches<<" batch_size "<<N<<" fraction "<<frac<<" zsh "<<zs<<" zd "<<zd<<" zv "<<zv<<" shift_fraction "<<shift_fraction<<"\n";progress.flush();
  cout<<setprecision(15)<<"hunt P "<<P<<" d "<<d<<" phase "<<phase<<" mstart "<<ms<<" policy "<<policy<<" sampled "<<phaseScores.size()<<" targets "<<joined(targets)<<endl;
  U totalScreened=0,totalDeep=0,totalTested=0,totalComplete=0,totalPRP=0,totalVerify=0;LD best=0;vector<LD>totalSh(targets.size()),totalDeepM(targets.size()),totalSelected(targets.size()),totalRetained(targets.size());
  int K=max(1,(int)ceil(N*frac)),Kdeep=min(N,max(K,2*K));
  // Bounded storage: up to two candidate survivor lists per deep candidate; if too large use a smaller batch.
  if((long double)Kdeep*s.W*2*sizeof(int)>2e9L)throw runtime_error("potential deep-pool memory too large; reduce batch_size or fraction");
  vector<int> active;if(policy=="tail")active.push_back(targets.size()-1);else if(policy=="ordinary")active.push_back(0);else if(policy=="mix"){for(int i=0;i<(int)targets.size();i++)active.push_back(i);}
  auto ended_reason=[&]{return stopping?"signal":cpu()-t0>=maxcpu?"cpu_budget":"count_budget";};
  for(int batch=0;batch<batches&&!expired();batch++){
   double tb=cpu();U start=ms+(U)batch*N*d,next=start;vector<Choice> all;all.reserve(N);vector<LD> shmass(targets.size()),depMass(targets.size()),selMass(targets.size()),retMass(targets.size());
   int screened=0,deepcount=0,tested=0,complete=0;U prp=0,ver=0;bool finished=false;
   for(int i=0;i<N;i++){
    if(expired())break;
    U m=start+(U)i*d;LD ln=s.lnB+logl(m),q=1/(ln*s.dS);auto G=gap_thresholds(targets,ln);auto [L,R]=s.scan_shallow(m);int shshift=0;if(shift_fraction>0){shshift=best_virtual_split(L,R,q,G.back(),(int)(shift_fraction*G.back())).shift;if(shshift){tie(L,R)=shifted(L,R,shshift);LD delta=log1pl(shshift*expl(-ln));ln+=delta;q=1/(ln*s.dS);G=gap_thresholds(targets,ln);}}
     auto v=profiles(L,R,q,G);add(shmass,v);all.push_back({m,move(v),0,shshift});screened++;
   }
   vector<LD> den=shmass;for(auto&x:den)x/=max(1,screened);
   for(auto&x:all)x.score=policy=="random"?generate_canonical<LD,64>(rng):objective(x.shallow,den,policy);
   auto cmp=[](auto&a,auto&b){if(a.score!=b.score)return a.score>b.score;return a.m<b.m;};
   // No PRP run on a partially screened batch: report consumed work, do not advance next_m.
   bool screened_full=screened==N;
   vector<Deep> pool;pool.reserve(Kdeep);
   if(screened_full&&!expired()){
    if(Kdeep<N)nth_element(all.begin(),all.begin()+Kdeep,all.end(),cmp);all.resize(Kdeep);sort(all.begin(),all.end(),cmp);
    for(auto& c:all){if(expired())break;LD ln=s.lnB+logl(c.m),q=1/(ln*s.dD);auto G=gap_thresholds(targets,ln);auto [L,R]=s.scan(c.m,zd);int shift=0;
     if(shift_fraction>0){shift=best_virtual_split(L,R,q,G.back(),(int)(shift_fraction*G.back())).shift;if(shift){tie(L,R)=shifted(L,R,shift);ln+=log1pl(shift*expl(-ln));q=1/(ln*s.dD);G=gap_thresholds(targets,ln);}}
     auto a=plan(R,L,q,G,active,loss,false),b=plan(L,R,q,G,active,loss,true);Orientation o=reward_per_test(a,den,policy)>=reward_per_test(b,den,policy)?move(a):move(b);
     LD score=policy=="random"?c.score:reward_per_test(o,den,policy);add(depMass,o.full);deepcount++;pool.push_back({move(c),move(L),move(R),move(o),score,shift});
    }
   }
   if(deepcount==Kdeep&&!expired()){
    sort(pool.begin(),pool.end(),[](auto&a,auto&b){if(a.score!=b.score)return a.score>b.score;return a.c.m<b.c.m;});
    // All known selected m values lie within the reserved batch. If interrupted, abandon the remainder of the reserved batch.
    next=start+(U)N*d;
    for(int i=0;i<K;i++){
     if(expired())break;
     auto& x=pool[i];auto&o=x.o;
     const auto& first_original=o.swap?x.L:x.R;
     const int cutoff_offset=o.cut<(int)first_original.size()?first_original[o.cut]:numeric_limits<int>::max();
     pair<vector<int>,vector<int>> verified;
     if(zv>zd)verified=s.verify_lists(x.c.m,x.L,x.R,x.shift);
     const auto& first=zv>zd?(o.swap?verified.first:verified.second):first_original;
     const auto& second=zv>zd?(o.swap?verified.second:verified.first):(o.swap?x.R:x.L);
     LD ln=s.lnB+logl(x.c.m);mpz_class center=s.B*(unsigned long)x.c.m, virtual_center=center+x.shift, n;int e1=-1,e2=-1,rank=-1,T=0,V=0;string status="first_exhausted";bool interrupted=false;
     tested++;
     for(int j=0;j<(int)first.size();j++){if(expired()){interrupted=true;break;}n=virtual_center+(o.swap?-first[j]:first[j]);T++;if(mpz_probab_prime_p(n.get_mpz_t(),1)>0){e1=first[j];rank=lower_bound(first_original.begin(),first_original.end(),e1)-first_original.begin();break;}}
     if(e1>=cutoff_offset&&!interrupted){status="second_exhausted";for(int h:second){if(expired()){interrupted=true;break;}n=virtual_center+(o.swap?h:-h);T++;if(mpz_probab_prime_p(n.get_mpz_t(),1)>0){e2=h;break;}}if(e2>=0)status="complete";}
     else if(rank>=0)status="conditional_prune";
     if(interrupted)status="interrupted";else{add(selMass,o.full);add(retMass,o.retained);}
     int vl=o.swap?e1:e2,vr=o.swap?e2:e1,gap=(vl>=0&&vr>=0)?vl+vr:-1;
     int left=vl>=0?vl-x.shift:-1,right=vr>=0?vr+x.shift:-1;
     LD merit=gap>=0?gap/(ln+log1pl(-left*expl(-ln))):-1;
     // All intervening integers were either exactly sieved composite or rejected by GMP PRP.
     // Recheck both endpoints for any >= min(30, highest target) and any new lane best.
     if(status=="complete"&&(merit>=min(30.L,targets.back())||merit>best)){n=center-left;int a=mpz_probab_prime_p(n.get_mpz_t(),25);n=center+right;int b=mpz_probab_prime_p(n.get_mpz_t(),25);V=2;if(!a||!b)status="endpoint_check_failed";}
     if(status=="complete"){complete++;if(merit>best){best=merit;progress<<"BEST "<<best<<" gap "<<gap<<" "<<x.c.m<<"*"<<P<<"#/"<<d<<(left<0?"+":"-")<<abs(left)<<" PRP "<<T<<"\n";progress.flush();cout<<"BEST "<<best<<" gap "<<gap<<" "<<x.c.m<<"*"<<P<<"#/"<<d<<(left<0?"+":"-")<<abs(left)<<endl;}}
     prp+=T;ver+=V;
     rows<<P<<','<<d<<','<<x.c.m<<','<<phase<<','<<policy<<','<<joined(targets)<<','<<joined(x.c.shallow)<<','<<joined(o.full)<<','<<joined(o.retained)<<','<<x.score<<','<<o.expected<<','<<(o.swap?'L':'R')<<','<<o.cut<<','<<rank<<','<<left<<','<<right<<','<<gap<<','<<merit<<','<<T<<','<<V<<','<<status<<','<<x.c.shshift<<','<<x.shift<<'\n';
     if(interrupted){rows.flush();break;}
    }
    finished=tested==K&&!expired();
    // Finish at exact batch boundary even if budget triggered immediately after final PRP.
    if(tested==K&&!expired())finished=true;
   }
   rows.flush();totalScreened+=screened;totalDeep+=deepcount;totalTested+=tested;totalComplete+=complete;totalPRP+=prp;totalVerify+=ver;add(totalSh,shmass);add(totalDeepM,depMass);add(totalSelected,selMass);add(totalRetained,retMass);
   stats<<batch<<','<<screened<<','<<deepcount<<','<<tested<<','<<complete<<','<<prp<<','<<ver<<','<<joined(shmass)<<','<<joined(depMass)<<','<<joined(selMass)<<','<<joined(retMass)<<','<<cpu()-tb<<','<<best<<','<<next<<','<<finished<<endl;
   progress<<"batch "<<batch<<" screened "<<totalScreened<<" deep_screened "<<totalDeep<<" tested "<<totalTested<<" complete "<<totalComplete<<" PRP "<<totalPRP<<" verify_PRP "<<totalVerify<<" cpu "<<cpu()-t0<<" best "<<best<<" shallow_mass "<<joined(totalSh)<<" deep_mass "<<joined(totalDeepM)<<" selected_mass "<<joined(totalSelected)<<" retained_mass "<<joined(totalRetained)<<" next_m "<<next<<" finished_batch "<<finished<<endl;
   if(batch%10==0||!finished)cout<<"progress batch "<<batch<<" screened "<<totalScreened<<" tested "<<totalTested<<" completed "<<totalComplete<<" PRP "<<totalPRP<<" cpu "<<cpu()-t0<<" next_m "<<next<<endl;
   if(!finished)break;
  }
  progress<<"STOP "<<ended_reason()<<" cpu "<<cpu()-t0<<endl;
  return 0;
 }catch(const exception&e){cerr<<"error: "<<e.what()<<'\n';return 2;}
}


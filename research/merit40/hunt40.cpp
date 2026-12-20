// Local extremal hunt, actual deterministic sieve and GMP probable-prime endpoints.
// Compile: g++ -O3 -std=c++17 hunt40_local.cpp -lgmpxx -lgmp -o hunt40_local
// Each process single-threaded; run disjoint lanes concurrently.
#include <gmpxx.h>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <queue>
#include <random>
#include <string>
#include <vector>
using namespace std;
using ull = unsigned long long;
using ld = long double;
double wall(){return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count();}
double cpu(){timespec t; clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t); return t.tv_sec+t.tv_nsec*1e-9;}
vector<int> primes(int z){
 vector<char> a(z+1,1); a[0]=a[1]=0;for(int p=2;p*p<=z;p++)if(a[p])for(int k=p*p;k<=z;k+=p)a[k]=0;
 vector<int>r;for(int p=2;p<=z;p++)if(a[p])r.push_back(p);return r;
}
struct Sieve{
 int P,d,W,zsh,zd;
 mpz_class B=1;
 ld lnB, dens0=1, densSh=1,densD=1;
 vector<int> ps,qs,rem;
 vector<uint8_t>base;
 Sieve(int P,int d,ull mhi,int zsh,int zd):P(P),d(d),zsh(zsh),zd(zd){
  ps=primes(zd);
  for(int p:ps){ if(p<=P){B*=p; dens0*=1-1.L/p;} if(p<=zsh)densSh*=1-1.L/p; densD*=1-1.L/p; }
  assert(mpz_divisible_ui_p(B.get_mpz_t(),d));B/=d;
  signed long exp;double frac=mpz_get_d_2exp(&exp,B.get_mpz_t());lnB=logl(frac)+exp*logl(2);
  W=(int)ceil(50*(lnB+logl(mhi)))+8;
  base.assign(2*W+1,1);
  for(int p:ps){int r=mpz_fdiv_ui(B.get_mpz_t(),p);if(!r){for(int k=W%p;k<=2*W;k+=p)base[k]=0;}else{qs.push_back(p);rem.push_back(r);}}
  base[W]=0;
 }
 pair<vector<int>,vector<int>> scan(ull m,int bound) const {
  vector<uint8_t>a=base;
  for(size_t i=0;i<qs.size()&&qs[i]<=bound;i++){
    int p=qs[i],r=(m%p*(ull)rem[i])%p;for(int k=(W%p+p-r)%p;k<=2*W;k+=p)a[k]=0;
  }
  vector<int>L,R;L.reserve(W/8);R.reserve(W/8);
  for(int k=1;k<=W;k++){if(a[W-k])L.push_back(k);if(a[W+k])R.push_back(k);}
  return make_pair(move(L),move(R));
 }
};
struct Profile{ld prob; vector<ld> zs;};
Profile model(const vector<int>& a,const vector<int>& b,ld q,int G) {
  Profile o;int n=a.size(),m=b.size();o.zs.resize(n+m+1,1);for(int k=1;k<=n+m;k++)o.zs[k]=o.zs[k-1]*(1-q);
  int j=m; ld f=0;
  for(int i=0;i<n;i++){while(j>0&&a[i]+b[j-1]>=G)j--;f+=q*o.zs[i]*(o.zs[j]-o.zs[m]);}
  o.prob=f;return o;
}
struct Plan{bool swap;int cut;ld loss,prob,expectedTests,ratio;};
Plan plan(const vector<int>&a,const vector<int>& b, ld q,int G,bool swap,ld maxloss){
 auto mod=model(a,b,q,G);auto&z=mod.zs;int n=a.size(),m=b.size(),j=m,cut=0;ld loss=0;
 for(int i=0;i<n;i++){
  while(j>0&&a[i]+b[j-1]>=G)j--;
  ld x=q*z[i]*(z[j]-z[m]);if(loss+x>maxloss*mod.prob)break;loss+=x;cut++;
 }
 // Finite profile exact expected PRP count (on both sides) and retained event mass.
 ld expected=(1-z[n])/q+(z[cut]-z[n])*(1-z[m])/q;
 ld reward=max((ld)0,mod.prob-loss);
 return {swap,cut,loss,reward,expected,reward/expected};
}
struct Choice{ull m; ld shallow; int phase;};
bool operator<(Choice const&a,Choice const&b){return a.shallow<b.shallow;}
int main(int argc,char**argv){
 if(argc!=10&&argc!=12){cerr<<"P d start_m batch_count batch_size fraction zsh zd out [maxcpu maxloss]\n";return 1;}
 int P=stoi(argv[1]),d=stoi(argv[2]);ull m0=stoull(argv[3]);
 int batches=stoi(argv[4]),N=stoi(argv[5]);double fraction=stod(argv[6]);int zsh=stoi(argv[7]),zd=stoi(argv[8]);string out=argv[9];double maxcpu=argc==12?stod(argv[10]):1e9;ld maxloss=argc==12?stold(argv[11]):.02L;
 Sieve s(P,d,m0+(ull)(batches+1)*N*d,zsh,zd);
 ld ln=s.lnB+logl(m0),q0=1/(ln*s.dens0);int G=(int)ceil(40*ln);
 vector<pair<ld,int>> phases;for(int r=1;r<d;r++)if(gcd(r,d)==1){
   ull t=m0+((ull)r+d-m0%d)%d;
   auto [L,R]=s.scan(t,P); phases.push_back({model(L,R,q0,G).prob,r});
 }
 sort(phases.rbegin(),phases.rend());int phase=phases.front().second;
 ull mstart=m0+((ull)phase+d-m0%d)%d;
 ofstream rows(out),progress(out+".progress"),stats(out+".batches");
 rows<<setprecision(17)<<"P,d,m,phase,shallow_f40,deep_f40,retained_f40,expected_PRPs,first_side,cut,first_rank,right,left,gap,merit,actualPRPs,status\n";
 stats<<"batch,screened,selected,completed,prp,shallow_probability_mass,selected_deep_probability_mass,retained_probability_mass,cpu_s,max_merit\n";
 progress<<setprecision(17)<<"P "<<P<<" d "<<d<<" phase "<<phase<<" mstart "<<mstart<<" G "<<G<<" W "<<s.W<<" phase_best_F40 "<<(double)phases.front().first<<" phase_median "<<(double)phases[phases.size()/2].first<<endl;
 cout<<"hunt "<<P<<"#/"<<d<<" phase "<<phase<<" start "<<mstart<<" G "<<G<<endl;
 ld massShallow=0,massDeep=0,massRetained=0;
 ull totalScreened=0, totalSelected=0,totalCompleted=0,totalPRPs=0;double best=0,t0=cpu();
 // deterministic top fraction from each disjoint batch; target40 only; use prp budget on retained (1-maxloss) of model tail.
 for(int batch=0;batch<batches && cpu()-t0<maxcpu;batch++){
  double t=cpu(); ull ms=mstart+(ull)batch*N*d;vector<Choice> c;c.reserve(N);
  ld shallowMass=0,deepMass=0,retainedMass=0;
  for(int i=0;i<N;i++){
   ull m=ms+(ull)i*d;ld lnN=s.lnB+logl(m),q=1/(lnN*s.densSh);int G=ceil(40*lnN);
   auto [L,R]=s.scan(m,zsh);ld f=model(L,R,q,G).prob;shallowMass+=f;
   c.push_back({m,f,phase});
  }
  int K=max(1,(int)ceil(fraction*N)); if(K<N)nth_element(c.begin(),c.begin()+K,c.end(),[](auto&a,auto&b){return a.shallow>b.shallow;});
  c.resize(K);sort(c.begin(),c.end(),[](auto&a,auto&b){return a.shallow>b.shallow;});
  int completed=0,prps=0;
  for(auto choice:c){
   ull m=choice.m;ld lnN=s.lnB+logl(m),q=1/(lnN*s.densD);int G=ceil(40*lnN);
   auto [L,R]=s.scan(m,zd);
   // Exact shallow and deep model values. First orientation chosen by retained model reward per expected PRP.
   auto a=plan(R,L,q,G,false,maxloss),b=plan(L,R,q,G,true,maxloss);auto p=a.ratio>=b.ratio?a:b;
   double F40=(double)(p.prob+p.loss);deepMass+=p.prob+p.loss;retainedMass+=p.prob;
   const auto&first=p.swap?L:R;const auto&second=p.swap?R:L;
   mpz_class center=s.B*(unsigned long)m,x;
   int firsthit=-1,secondhit=-1,k=0,rank=-1,T=0;
   for(int h:first){x=center+(p.swap?-h:h);T++;if(mpz_probab_prime_p(x.get_mpz_t(),1)>0){firsthit=h;rank=k;break;}++k;}
   string stat="first_exhausted";
   if(rank>=p.cut){
    stat="second_exhausted";
    for(int h:second){x=center+(p.swap?h:-h);T++;if(mpz_probab_prime_p(x.get_mpz_t(),1)>0){secondhit=h;break;}}
    if(secondhit>=0)stat="complete";
   }else if(rank>=0)stat="conditional_prune";
   int right=p.swap?secondhit:firsthit,left=p.swap?firsthit:secondhit;
   int gap=right>=0&&left>=0?right+left:-1;
   // m has >100 digits; log(center) vs log(lower endpoint) difference < numerical precision.
   double merit=gap>=0?(double)(gap/lnN):-1;
   if(gap>=0){
    completed++; if(merit>best){best=merit;progress<<"BEST "<<best<<" gap "<<gap<<" "<<m<<"*"<<P<<"#/"<<d<<"-"<<left<<" PRPs "<<T<<" targetF40 "<<F40<<endl;cout<<"BEST "<<best<<" "<<m<<"*"<<P<<"#/"<<d<<"-"<<left<<" gap "<<gap<<endl;}
    if(merit>=35||merit>=40) {
     x=center-left;int vp=mpz_probab_prime_p(x.get_mpz_t(),25);x=center+right;int vq=mpz_probab_prime_p(x.get_mpz_t(),25);
     if(!vp||!vq)stat="endpoint_check_failed";
    }
   }
   prps+=T;
   rows<<P<<','<<d<<','<<m<<','<<phase<<','<<(double)choice.shallow<<','<<F40<<','<<(double)p.prob<<','<<(double)p.expectedTests<<','<<(p.swap?"L":"R")<<','<<p.cut<<','<<rank<<','<<right<<','<<left<<','<<gap<<','<<merit<<','<<T<<','<<stat<<'\n';
  }
  rows.flush();totalScreened+=N;totalSelected+=K;totalCompleted+=completed;totalPRPs+=prps;massShallow+=shallowMass;massDeep+=deepMass;massRetained+=retainedMass;
  stats<<batch<<','<<N<<','<<K<<','<<completed<<','<<prps<<','<<(double)shallowMass<<','<<(double)deepMass<<','<<(double)retainedMass<<','<<cpu()-t<<','<<best<<endl;
  progress<<"batch "<<batch<<" total_screened "<<totalScreened<<" total_selected "<<totalSelected<<" total_completed "<<totalCompleted<<" total_PRPs "<<totalPRPs<<" cpu_s "<<cpu()-t0<<" best "<<best<<" massShallow "<<(double)massShallow<<" massDeep "<<(double)massDeep<<" massRetained "<<(double)massRetained<<endl;
  if(batch%10==0)cout<<"progress "<<batch<<" screened "<<totalScreened<<" selected "<<totalSelected<<" completed "<<totalCompleted<<" PRPs "<<totalPRPs<<" cpu "<<cpu()-t0<<" best "<<best<<endl;
 }
}

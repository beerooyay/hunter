// Build against the pinned public MECH v8 sieve and residue proxy.
#define main mech_v8_main
#include "mech.cpp"
#undef main
#include <chrono>
#include <omp.h>
using Clock=std::chrono::steady_clock;
static Clock::time_point end_at;
static bool expired(){return stopping || Clock::now()>=end_at;}

struct Decision {
 double rate=0;
 bool left_first=false;
 vector<double> conditional;
};
// Joint distribution of the two first surviving endpoints. Price an optional
// second side conditional on the exact gap sizes it can still improve.
Decision decide(const vector<int>& L,const vector<int>& R,const vector<uint8_t>& wins,
                int min_gap,double q) {
 vector<double> w(max(L.size(),R.size())+1,1);
 for(size_t i=1;i<w.size();i++)w[i]=w[i-1]*(1-q);
 vector<double> l(L.size()),r(R.size());
 int lo=R.size();
 for(size_t i=0;i<L.size() && w[i]>1e-9;i++){
   while(lo && L[i]+R[lo-1]>=min_gap)--lo;
   double a=0;
   for(size_t j=lo;j<R.size()&&w[i]*w[j]>1e-9;j++){
     auto b=wins[L[i]+R[j]];
     a+=b*w[j]; r[j]+=b*w[i];
   }
   l[i]=a;
 }
 Decision best;
 for(int side=0;side<2;side++){
   auto& v=side?l:r;
   double p1=1-w[v.size()],p2=1-w[side?R.size():L.size()];
   if(p1<=0||p2<=0)continue;
   for(auto& t:v)t*=q;
   double rate=0;
   for(int k=0;k<6;k++){
     double reward=0,cont=0;
     for(size_t i=0;i<v.size();i++)if(v[i]>rate*p2){
       reward+=q*w[i]*v[i];cont+=q*w[i];
     }
     rate=reward/(p1+cont*p2);
   }
   if(rate>best.rate)best={rate,bool(side),move(v)};
 }
 return best;
}
// For giant endpoints the team works through adjacent offsets in order.
// A later endpoint cannot win until all preceding offsets have been checked.
int nearest(const mpz_class& center,const vector<int>& off,int sign,int threads,long& tests){
 for(int i=0;i<(int)off.size()&&!expired();i+=threads){
   int end=min(i+threads,(int)off.size()),first=end;
   #pragma omp parallel for if(threads>1) num_threads(threads) reduction(min:first)
   for(int j=i;j<end;j++){
     mpz_class t=center+sign*off[j];
     if(mpz_probab_prime_p(t.get_mpz_t(),1)) first=min(first,j);
   }
   tests+=end-i;
   if(first<end)return off[first];
 }
 return -1;
}
int sprint(int argc,char**argv){
 if(argc!=11)throw runtime_error("expected P d phase start stop seconds threads mode records output");
 int P=stoi(argv[1]),d=stoi(argv[2]),phase=stoi(argv[3]);
 U start=stoull(argv[4]),stop=stoull(argv[5]);
 double seconds=stod(argv[6]); int nt=stoi(argv[7]); string mode=argv[8];
 bool discovery=mode=="new";
 if((!discovery&&mode!="volume")||nt<1||nt>4||seconds<=0||seconds>7200||
    start>=stop||phase<=0||phase>=d||gcd(phase,d)!=1)throw runtime_error("bad lane");
 signal(SIGTERM,stop_signal);signal(SIGINT,stop_signal);
 end_at=Clock::now()+chrono::milliseconds((long long)(seconds*1000));
 int shallow=50000,deep=1000000,finalZ=discovery?50000000:20000000;
 Sieve s(P,d,stop,shallow,deep,finalZ,23,1);
 s.set_phase(phase);
 vector<double> old(s.W*2+1);
 ifstream file(argv[9]); int gap,rows=0;double merit;string rest;
 while(file>>gap>>merit){
   getline(file,rest);
   if(gap>0&&gap<(int)old.size())old[gap]=merit;
   rows++;
 }
 if(rows<100000||old[2]<=0)throw runtime_error("invalid records");
 vector<uint8_t> wins(old.size());
 int g0=0;
 double ln=s.lnB+logl(stop);
 for(int g=2;g<(int)wins.size();g+=2)if(!old[g]||(!discovery && g/ln>old[g]+.00005)){
   wins[g]=1;if(!g0)g0=g;
 }
 if(!g0)throw runtime_error("no eligible sizes");
 ofstream out(argv[10]);out.exceptions(ios::badbit|ios::failbit);
 out<<"P,d,m,left,right,gap,merit,status,actual_PRPs,rate,elapsed_ms"<<endl;
 U m=start+(phase+d-start%d)%d;
 int N=discovery?56:160,K=discovery?3:8;
 double q=1/(ln*s.dD),qs=1/(ln*s.dS);
 int target=discovery?int(ln*11):int(ln*20);
 long tests=0;unsigned count=0;
 while(!expired()&&m<stop){
   vector<pair<double,U>> list;
   for(int i=0;i<N&&m<stop&&!expired();i++,m+=d){
     auto [L,R]=s.scan_shallow(m);
     list.emplace_back(profiles(L,R,qs,{target})[0],m);
   }
   sort(list.rbegin(),list.rend());
   Decision top;U win=0;vector<int>L,R;
   for(int i=0;i<min(K,int(list.size()))&&!expired();i++){
     auto trial=list[i].second;
     auto [l,r]=s.scan(trial,deep);
     auto plan=decide(l,r,wins,g0,q);
     if(plan.rate>top.rate){top=move(plan);L=move(l);R=move(r);win=trial;}
   }
   if(expired())break;
   if(!win)continue;
   auto kept=s.verify_lists(win,L,R);
   bool left=top.left_first;
   const auto& primary=left?kept.first:kept.second;
   const auto& other=left?kept.second:kept.first;
   const auto& orig=left?L:R;
   mpz_class center=s.B*(unsigned long)win;
   long before=tests;
   int a=nearest(center,primary,left?-1:1,nt,tests),b=-1;
   if(a>0 && !expired()){
     size_t rank=lower_bound(orig.begin(),orig.end(),a)-orig.begin();
     if(top.conditional.at(rank)>=top.rate*.85)
       b=nearest(center,other,left?1:-1,nt,tests);
   }
   int l=left?a:b,r=left?b:a,g=(l>0&&r>0)?l+r:-1;
   bool late=expired();
   long elapsed=chrono::duration_cast<chrono::milliseconds>(Clock::now()-end_at).count()+llround(seconds*1000);
   out<<P<<','<<d<<','<<win<<','<<l<<','<<r<<','<<g<<','<<setprecision(15)
      <<(g>0?g/(s.lnB+logl(win)):-1)<<','<<(late?"interrupted":g>0?"complete":"partial")
      <<','<<(tests-before)<<','<<top.rate<<','<<elapsed<<endl;
   count++;
 }
 cout<<"prescreen_cursor "<<m<<" decisions "<<count<<" tests "<<tests<<endl;
 return expired()?0:3;
}
// Independent resieve of the whole interval with a separate sieve and GMP.
int verify(int argc,char**argv){
 if(argc!=8)return 2;
 int p=stoi(argv[2]),d=stoi(argv[3]),l=stoi(argv[5]),r=stoi(argv[6]),threads=stoi(argv[7]);
 mpz_class m(argv[4]),base=1;
 if(l<=0||r<=0||l>1500000||r>1500000||threads<1||threads>4||p<3||p>25000||d<1||m<2)return 2;
 mpz_primorial_ui(base.get_mpz_t(),p);
 if(!mpz_divisible_ui_p(base.get_mpz_t(),d))return 2;
 mpz_class a=base/d*m-l,b=a+l+r;
 if(mpz_probab_prime_p(a.get_mpz_t(),50)==0||mpz_probab_prime_p(b.get_mpz_t(),50)==0)return 1;
 int g=l+r;
 vector<uint8_t> possible(g,1);
 for(int k:primes(p>10000?50000000:10000000)){
   int rem=mpz_fdiv_ui(a.get_mpz_t(),k);
   for(int i=k-rem;i<g;i+=k)possible[i]=0;
 }
 int bad=0;
 vector<int> survivors;
 for(int i=1;i<g;i++)if(possible[i])survivors.push_back(i);
 #pragma omp parallel for num_threads(threads) schedule(dynamic,1) reduction(+:bad)
 for(size_t i=0;i<survivors.size();i++){
   mpz_class z=a+survivors[i];if(mpz_probab_prime_p(z.get_mpz_t(),25))bad++;
 }
 if(bad)return 1;
 long e=0;double f=mpz_get_d_2exp(&e,a.get_mpz_t());
 cout<<setprecision(17)<<g/(logl(f)+e*logl(2.L))<<endl;
 return 0;
}
int main(int argc,char**argv){
 try{
   if(argc>1&&string(argv[1])=="verify")return verify(argc,argv);
   return sprint(argc,argv);
 }catch(const exception&e){cerr<<e.what()<<endl;return 2;}
}

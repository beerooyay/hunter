#define main omitted_main
#include "../mech-v8/mech.cpp"
#undef main
int main(int argc,char**argv){
 int lo=atoi(argv[1]),hi=atoi(argv[2]); U M=20000000000000ULL;
 cout<<"P,d,phase,ln,F30t,F40t,F40_per_ms\n";
 for(int P:primes(hi)) if(P>=lo) for(U d:{210ULL,2310ULL}){
   Sieve s(P,d,M,10000,10000,10000,40,1);
   LD ln=s.lnB+logl(M),q=1/(ln*s.dP);auto G=gap_thresholds({30,40},ln);
   LD best=-1;U bp=0;Orientation bo;
   for(U ph=1;ph<=d/2;ph++)if(gcd(ph,d)==1){
     auto [L,R]=s.phase_scan(ph);
     auto a=plan(L,R,q,G,{0,1},.02,false),b=plan(R,L,q,G,{0,1},.02,true);
     auto o=a.retained.back()/a.expected>b.retained.back()/b.expected?a:b;
     LD v=o.retained.back()/o.expected; if(v>best){best=v;bp=ph;bo=o;}
   }
   LD digits=ln/logl(10), ms=2.19L*powl(digits/611.L,2.8L);
   cout<<P<<','<<d<<','<<bp<<','<<(double)ln<<','<<(double)(bo.retained[0]/bo.expected)<<','<<(double)best<<','<<(double)(best/ms)<<endl;
 }
}

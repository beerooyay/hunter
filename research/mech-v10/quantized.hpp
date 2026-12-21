// Mean-zero, CRT-orthogonal residue-table quantization.
// Every signed int16 accumulation is bounded by sum of the table maxima.
// Full exact profile/PRP verification remains untouched.
struct QuantizedProxy {
 struct QT {int p,dinv;vector<int16_t> score;};
 const ResidueProxy &base;vector<QT> primes; double scale=0, maxerr=0, predicted_var=0, maxmax=0,error_var=0;bool refine=false;
 QuantizedProxy(const ResidueProxy &r,bool ref):base(r),refine(ref) {
  vector<double> mu;
  for(auto &p:r.primes){
   double mean=accumulate(p.score.begin(),p.score.end(),0.)/p.p;mu.push_back(mean);
   double vmax=0,v=0;
   for(auto x:p.score){vmax=max(vmax,abs(x-mean));v+=(x-mean)*(x-mean);}
   predicted_var+=v/p.p;maxmax+=vmax;
  }
  if(!r.primes.size()||maxmax==0)return;
  scale=(32760-r.primes.size()*.5)/maxmax;
  long norm=0;
  for(int i=0;i<(int)r.primes.size();i++){
   auto &p=r.primes[i]; vector<int16_t> v(p.p);int m=0;double er=0,ev=0,em=0;
   for(int j=0;j<p.p;j++){auto u=llround(scale*(p.score[j]-mu[i]));if(abs(u)>32760)throw runtime_error("quantized element overflow");v[j]=u;m=max(m,abs((int)u));
    double delta=u/scale-(p.score[j]-mu[i]);er=max(er,abs(delta));ev+=delta*delta;em+=delta;}
   norm+=m;maxerr+=er;error_var+=ev/p.p-em*em/(p.p*(double)p.p);
   primes.push_back({p.p,p.dinv,move(v)});
  }
  if(norm>32760)throw runtime_error("int16 aggregate bound failed");
 }
 vector<int16_t> scores(U start,int n) const {
  vector<int16_t> sum(n,0);
  auto addq=[](int16_t* dst,const int16_t* src,int count){for(int i=0;i<count;i++)dst[i]+=src[i];};
  for(auto &p:primes){
   const int off=(start%p.p*U(p.dinv))%p.p;
   const int first=min(n,p.p-off);const int16_t *src=p.score.data();int16_t *dst=sum.data();
   addq(dst,src+off,first);dst+=first;int left=n-first;
   while(left>=p.p){addq(dst,src,p.p);dst+=p.p;left-=p.p;}addq(dst,src,left);
  }return sum;
 }
 vector<int> select(U start,int n,int k, int refine_mult=2)const{
  auto q=scores(start,n);vector<int> ids(n);iota(ids.begin(),ids.end(),0);
  auto cmp=[&](int a,int b){return q[a]!=q[b]?q[a]>q[b]:a<b;};
  int take=refine?min(n,k*refine_mult):k;
  if(take<n)nth_element(ids.begin(),ids.begin()+take,ids.end(),cmp);ids.resize(take);
  if(refine && take>k){
   // Recompute full original float score only on chosen shortlist.
   vector<float> v(take,0);for(auto &p:base.primes){int off=start%p.p*U(p.dinv)%p.p;for(int i=0;i<take;i++)v[i]+=p.score[(off+ids[i])%p.p];}
   vector<int> idx(take);iota(idx.begin(),idx.end(),0);auto exactcmp=[&](int a,int b){return v[a]!=v[b]?v[a]>v[b]:ids[a]<ids[b];};
   nth_element(idx.begin(),idx.begin()+k,idx.end(),exactcmp);vector<int> out;for(int i=0;i<k;i++)out.push_back(ids[idx[i]]);ids.swap(out);
  }
  sort(ids.begin(),ids.end());return ids;
 }
};

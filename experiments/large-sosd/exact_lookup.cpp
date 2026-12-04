// Development experiment: range-scaled directory and sampled-key directory.
// Related to SOSD and radix directory methods; not a new learned index claim.
// Input: SOSD little-endian uint64 count followed by sorted uint32/uint64 keys.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
using Clock=std::chrono::steady_clock;
using U=uint64_t;
static U ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
struct Mapping{
 int fd=-1; size_t bytes=0; void* p=MAP_FAILED;
 explicit Mapping(const char* path){
   fd=open(path,O_RDONLY); if(fd<0) throw std::runtime_error("open");
   struct stat s{}; if(fstat(fd,&s)||s.st_size<8) throw std::runtime_error("size");
   bytes=s.st_size; p=mmap(nullptr,bytes,PROT_READ,MAP_PRIVATE,fd,0);
   if(p==MAP_FAILED) throw std::runtime_error("mmap");
 }
 ~Mapping(){if(p!=MAP_FAILED)munmap(p,bytes); if(fd>=0)close(fd);}
};
template<class T> struct Index {
 const T* a; U n; T min,max;
 static constexpr U B=65536, S=4096;
 std::vector<U> offsets; std::vector<T> samples;
 Index(const T* p,U count):a(p),n(count),min(p[0]),max(p[count-1]){}
 U bin(T x) const{
   if(x<=min)return 0;
   if(x>=max)return B-1;
   return U(((__uint128_t(x)-min)*B)/(__uint128_t(max)-min+1));
 }
 void build_bins(){
   offsets.assign(B+1,n); U i=0;
   for(U b=0;b<B;b++){while(i<n&&bin(a[i])<b)++i; offsets[b]=i;}
   offsets[B]=n;
 }
 void build_samples(){ for(U i=0;i<n;i+=S)samples.push_back(a[i]); }
 U binary(T x)const{return std::lower_bound(a,a+n,x)-a;}
 U radix(T x)const{
   if(x<min)return 0; if(x>max)return n;
   const U b=bin(x); return std::lower_bound(a+offsets[b],a+offsets[b+1],x)-a;
 }
 U sampled(T x)const{
   U k=std::lower_bound(samples.begin(),samples.end(),x)-samples.begin();
   U lo=k? (k-1)*S:0,hi=std::min(n,k*S+1);
   return std::lower_bound(a+lo,a+hi,x)-a;
 }
};
template<class T> void experiment(const Mapping& m,U count,U seed){
 if(count==0||count>(m.bytes-8)/sizeof(T)||m.bytes!=8+count*sizeof(T))
   throw std::runtime_error("SOSD layout mismatch");
 auto a=reinterpret_cast<const T*>(static_cast<const unsigned char*>(m.p)+8);
 if(!std::is_sorted(a,a+count))throw std::runtime_error("unsorted corpus");
 Index<T> idx(a,count); auto t=Clock::now();idx.build_bins();U rb=ns(t);
 t=Clock::now();idx.build_samples();U sb=ns(t);
 std::mt19937_64 rng(seed);std::vector<T> q; q.reserve(200004);
 // Three fixed workload strata: existing keys, successors, full-domain keys.
 for(U i=0;i<200000;i++){T x=a[rng()%count];
   if(i%3==1&&x<std::numeric_limits<T>::max())++x;
   if(i%3==2)x=static_cast<T>(rng());
   q.push_back(x);}
 q.push_back(0);q.push_back(std::numeric_limits<T>::max());q.push_back(a[0]);q.push_back(a[count-1]);
 std::vector<U> oracle;oracle.reserve(q.size());for(T x:q)oracle.push_back(idx.binary(x));
 for(U i=0;i<q.size();i++)if(idx.radix(q[i])!=oracle[i]||idx.sampled(q[i])!=oracle[i])
   throw std::runtime_error("lower_bound oracle mismatch");
 // Deliberate duplicate/boundary controls, including all-identical data.
 for(auto v: {std::vector<T>{0,0,0,1,1,5,5},std::vector<T>{7,7,7,7},
               std::vector<T>{0,std::numeric_limits<T>::max()}}){
   Index<T> z(v.data(),v.size());z.build_bins();z.build_samples();
   for(T x: {T(0),T(1),T(2),T(5),T(7),T(8),std::numeric_limits<T>::max()})
     if(z.binary(x)!=z.radix(x)||z.binary(x)!=z.sampled(x))throw std::runtime_error("duplicate control");
 }
 std::cout<<"{\"keys\":"<<count<<",\"key_bytes\":"<<sizeof(T)<<",\"queries\":"<<q.size()
 <<",\"seed\":"<<seed<<",\"mismatches\":0,\"radix_build_ns\":"<<rb
 <<",\"sample_build_ns\":"<<sb<<",\"radix_index_bytes\":"<<idx.offsets.capacity()*sizeof(U)
 <<",\"sample_index_bytes\":"<<idx.samples.capacity()*sizeof(T)<<",\"raw_key_bytes\":"<<count*sizeof(T)
 <<",\"blocks\":[";
 for(int b=0;b<7;b++){std::vector<int> order{0,1,2};std::shuffle(order.begin(),order.end(),rng);
  U times[3]={}; for(int arm:order){U sum=0;auto start=Clock::now();
   for(T x:q){U v=arm==0?idx.binary(x):arm==1?idx.radix(x):idx.sampled(x);sum+=v;}
   times[arm]=ns(start);U expected=0;for(U v:oracle)expected+=v;
   if(sum!=expected)throw std::runtime_error("timed checksum mismatch");}
  if(b)std::cout<<",";
  std::cout<<"{\"binary_ns\":"<<times[0]<<",\"radix_ns\":"<<times[1]<<",\"sample_ns\":"<<times[2]<<"}";
 }
 std::cout<<"],\"limits\":[\"single hosted runner\",\"warm lower_bound only\",\"no production integration\",\"not PGM/RadixSpline comparison\"]}\n";
}
int main(int argc,char** argv){
 if(argc!=4)return 2;
 try{Mapping m(argv[1]);U n=*static_cast<const U*>(m.p);U seed=std::stoull(argv[3]);
  std::string width=argv[2];if(width=="32")experiment<uint32_t>(m,n,seed);
  else if(width=="64")experiment<uint64_t>(m,n,seed);else return 2;
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

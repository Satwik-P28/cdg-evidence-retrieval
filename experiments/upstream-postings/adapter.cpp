// CDG adapter around the unmodified research kernels in third_party/intersection.cpp.
// No persisted format change. Inputs must be sorted unique uint32 postings.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <vector>
namespace SIMDCompressionLib {
std::size_t scalar(const uint32_t*,std::size_t,const uint32_t*,std::size_t,uint32_t*);
std::size_t onesidedgallopingintersection(const uint32_t*,std::size_t,const uint32_t*,std::size_t,uint32_t*);
}
extern "C" std::size_t cdg_shifted_intersect(const uint32_t* data,const uint32_t* ends,
    uint32_t m,uint32_t* out,uint32_t cap,int gallop) noexcept {
    const auto bad=std::numeric_limits<std::size_t>::max();
    if(!data||!ends||!out||m==0||m>64||ends[0]!=0||ends[m]>16000000)return bad;
    try {
        std::vector<std::vector<uint32_t>> shifted(m);
        for(uint32_t i=0;i<m;++i){
            if(ends[i]>ends[i+1])return bad;
            auto &v=shifted[i];v.reserve(ends[i+1]-ends[i]);
            for(uint32_t j=ends[i];j<ends[i+1];++j){
                if(j>ends[i]&&data[j-1]>=data[j])return bad;
                if(data[j]>=i)v.push_back(data[j]-i);
            }
            if(v.empty())return 0;
        }
        std::sort(shifted.begin(),shifted.end(),[](const auto&a,const auto&b){return a.size()<b.size();});
        auto current=std::move(shifted[0]);std::vector<uint32_t> tmp(current.size());
        for(uint32_t i=1;i<m&&!current.empty();++i){
            const auto& next=shifted[i];
            auto fn=gallop?SIMDCompressionLib::onesidedgallopingintersection:SIMDCompressionLib::scalar;
            auto n=fn(current.data(),current.size(),next.data(),next.size(),tmp.data());
            if(n>current.size())return bad;
            current.assign(tmp.begin(),tmp.begin()+n);
        }
        if(current.size()>cap)return bad;
        std::copy(current.begin(),current.end(),out);
        return current.size();
    } catch(...) {return bad;}
}

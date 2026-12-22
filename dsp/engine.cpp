#include "engine.hpp"
#include <algorithm>
#include <cmath>

namespace soundbox {
const char* name(Kind k) noexcept {
    switch(k) { case Kind::Gain:return "gain"; case Kind::Reverse:return "reverse";
    case Kind::Ring:return "ring"; case Kind::Echo:return "echo"; case Kind::Rate:return "rate"; }
    return "unknown";
}
void peak_limit(Buffer x, float ceiling) noexcept {
    if (!x.data || x.count>x.capacity || !std::isfinite(ceiling)) return;
    ceiling=std::clamp(ceiling,0.0f,1.0f);
    float peak=0;
    for(std::size_t i=0;i<x.count;++i) {
        if(!std::isfinite(x.data[i])) x.data[i]=0;
        peak=std::max(peak,std::abs(x.data[i]));
    }
    const float g=peak>ceiling ? ceiling/peak : 1.0f;
    for(std::size_t i=0;i<x.count;++i) x.data[i]*=g;
}
Status process(Buffer& x, Buffer s, const Effect* chain, std::size_t count) noexcept {
    if(!x.data || x.count>x.capacity || (count && !chain)) return Status::Invalid;
    // Validate all parameters and predict intermediate lengths before modifying data.
    std::size_t n=x.count;
    for(std::size_t j=0;j<count;++j) {
        const auto e=chain[j];
        if(!std::isfinite(e.a)||!std::isfinite(e.b)) return Status::Invalid;
        switch(e.kind) {
            case Kind::Gain: if(e.a<0||e.a>4) return Status::Invalid; break;
            case Kind::Reverse: break;
            case Kind::Ring: if(e.a<0||e.a>12000||e.b<0||e.b>1) return Status::Invalid; break;
            case Kind::Echo: if(e.a<1||e.a>2000||std::abs(e.b)>0.85f) return Status::Invalid; break;
            case Kind::Rate:
                if(e.a<0.5f||e.a>2.0f||!s.data||s.data==x.data) return Status::Invalid;
                if(n>s.capacity) return Status::CapacityExceeded;
                n=static_cast<std::size_t>(std::ceil(static_cast<double>(n)/e.a));
                if(n>x.capacity) return Status::CapacityExceeded;
                break;
            default: return Status::Invalid;
        }
    }
    for(std::size_t j=0;j<count;++j) {
        const auto e=chain[j];
        switch(e.kind) {
        case Kind::Gain:
            for(std::size_t i=0;i<x.count;++i) x.data[i]*=e.a;
            break;
        case Kind::Reverse: std::reverse(x.data,x.data+x.count); break;
        case Kind::Ring: {
            constexpr float tau=6.28318530718f;
            float sn=0,cs=1;
            const float step=tau*e.a/sample_rate, ds=std::sin(step), dc=std::cos(step);
            for(std::size_t i=0;i<x.count;++i) {
                x.data[i]*=(1-e.b)+e.b*sn;
                const float next=sn*dc+cs*ds;
                cs=cs*dc-sn*ds; sn=next;
                if((i&1023)==1023) { const float norm=std::hypot(sn,cs); if(norm>0){sn/=norm;cs/=norm;} }
            }
            break;
        }
        case Kind::Echo: {
            const std::size_t delay=static_cast<std::size_t>(e.a*sample_rate/1000);
            for(std::size_t i=delay;i<x.count;++i) x.data[i]+=e.b*x.data[i-delay];
            break;
        }
        case Kind::Rate: {
            if(!x.count) break;
            std::copy(x.data,x.data+x.count,s.data);
            const auto old=x.count;
            x.count=static_cast<std::size_t>(std::ceil(static_cast<double>(old)/e.a));
            for(std::size_t i=0;i<x.count;++i) {
                // Initial low-cost linear resampler; anti-aliasing is a future task.
                const double p=std::min(static_cast<double>(i)*e.a,static_cast<double>(old-1));
                auto k=static_cast<std::size_t>(p);
                const auto k2=std::min(k+1,old-1);
                const float f=static_cast<float>(p-k);
                x.data[i]=s.data[k]+f*(s.data[k2]-s.data[k]);
            }
            break;
        }
        }
    }
    return Status::Ok;
}
}

#include "engine.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>

namespace soundbox {
namespace {
constexpr float pi = 3.14159265358979323846f;
constexpr Parameter unused{"", "", 0, 0, 0, false};
constexpr Descriptor registry[] = {
    {Kind::Gain,"gain","utility",1,1,{{"gain","linear",0,4,1,false},unused,unused},false,false},
    {Kind::Reverse,"reverse","sample",1,0,{unused,unused,unused},false,true},
    {Kind::Ring,"ring","modulation",1,2,{{"frequencyHz","Hz",0,12000,75,true},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Echo,"echo","delay",2,2,{{"delayMs","ms",1,2000,240,false},{"feedback","ratio",-0.85f,0.85f,0.4f,false},unused},true,false},
    {Kind::Rate,"rate","pitch",1,1,{{"ratio","x",0.5f,2,1,false},unused,unused},true,true},
    {Kind::Crop,"crop","sample",1,2,{{"start","ratio",0,1,0,false},{"end","ratio",0,1,1,false},unused},true,true},
    {Kind::Lowpass,"lowpass","filter",1,1,{{"frequencyHz","Hz",20,20000,2000,true},unused,unused},false,false},
    {Kind::Highpass,"highpass","filter",1,1,{{"frequencyHz","Hz",20,20000,100,true},unused,unused},false,false},
    {Kind::Allpass,"allpass","filter",1,2,{{"coefficient","ratio",-0.95f,0.95f,0.5f,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::PeakEq,"peakEq","filter",1,3,{{"frequencyHz","Hz",20,20000,600,true},{"gainDb","dB",-24,24,0,false},{"q","",0.1f,12,0.707f,false}},false,false},
    {Kind::WaveShape,"waveshape","distortion",1,2,{{"drive","x",1,20,3,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Normalize,"normalize","utility",1,1,{{"peak","linear",0.01f,1,0.5f,false},unused,unused},false,true},
    {Kind::Repeat,"repeat","sample",1,3,{{"passes","",1,8,2,false,true},{"decay","ratio",0,1,1,false},{"fadeMs","ms",0,20,3,false}},true,true},
    {Kind::Stutter,"stutter","sample",1,3,{{"sliceMs","ms",5,1000,90,false},{"repeats","",1,16,3,false,true},{"fadeMs","ms",0,20,3,false}},false,true},
    {Kind::Slice,"slice","sample",1,3,{{"divisions","",1,32,4,false,true},{"index","",1,32,1,false,true},{"fadeMs","ms",0,20,3,false}},true,true},
    {Kind::Shuffle,"shuffle","sample",1,3,{{"sliceMs","ms",5,1000,120,false},{"seed","",1,65535,1,false,true},{"fadeMs","ms",0,20,3,false}},false,true},
    {Kind::PingPong,"pingPong","sample",1,3,{{"passes","",1,8,2,false,true},{"decay","ratio",0,1,1,false},{"fadeMs","ms",0,20,3,false}},true,true}
};
bool valid(const Buffer& b) noexcept {
    return b.data && b.count <= b.capacity && b.capacity <= max_buffer_samples && supported_rate(b.rate);
}
bool overlap(const Buffer& a,const Buffer& b) noexcept {
    const auto x=reinterpret_cast<std::uintptr_t>(a.data), y=reinterpret_cast<std::uintptr_t>(b.data);
    if (!a.capacity || !b.capacity) return false;
    return x<=y ? y-x<a.capacity*sizeof(float) : x-y<b.capacity*sizeof(float);
}
bool cancelled(const Hooks& h) noexcept {return h.cancelled && h.cancelled(h.user);}
bool checkpoint(const Hooks& h, std::size_t i) noexcept {return (i&1023u)==0 && cancelled(h);}
const Descriptor* descriptor(Kind k) noexcept {
    for(const auto& d:registry) if(d.kind==k) return &d;
    return nullptr;
}
std::size_t samples_ms(float ms,unsigned rate) noexcept {
    return static_cast<std::size_t>(ms*static_cast<float>(rate)/1000.0f+0.5f);
}
std::size_t crop_first(std::size_t n,float a) noexcept {return static_cast<std::size_t>(std::floor(n*static_cast<double>(a)));}
std::size_t crop_last(std::size_t n,float b) noexcept {return std::min(n,static_cast<std::size_t>(std::ceil(n*static_cast<double>(b))));}
Status check_finite(const Buffer& x,const Hooks& h) noexcept {
    for(std::size_t i=0;i<x.count;++i){
        if(checkpoint(h,i)) return Status::Cancelled;
        if(!std::isfinite(x.data[i])) return Status::NonFinite;
    }
    return Status::Ok;
}
// Non-overlapping linear edge fades. At interior joints the samples on either
// side independently approach zero; no duration loss, overlap or extra scratch.
Status edge_fades(float* a,std::size_t len,std::size_t requested,bool in,bool out,const Hooks& h) noexcept {
    const auto f=std::min(len/2,requested);
    for(std::size_t i=0;i<f;++i){
        if(checkpoint(h,i)) return Status::Cancelled;
        const float g=f>1?static_cast<float>(i)/(f-1):0.f;
        if(in)a[i]*=g;
        if(out)a[len-1-i]*=g;
    }
    return Status::Ok;
}
std::size_t slice_boundary(std::size_t n,std::size_t index,std::size_t divisions) noexcept {
    return static_cast<std::size_t>(static_cast<uint64_t>(n)*index/divisions);
}
uint32_t random_next(uint32_t& state) noexcept {
    // Explicit deterministic unsigned arithmetic, identical on desktop/ESP.
    state^=state<<13;state^=state>>17;state^=state<<5;return state;
}
Status apply(Buffer& x,Buffer s,Effect e,const Hooks& h) noexcept {
    auto* a=x.data; const auto rate=x.rate; const std::size_t n=x.count;
    switch(e.kind) {
    case Kind::Gain:
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled; a[i]*=e.a;} break;
    case Kind::Reverse:
        for(std::size_t i=0;i<n/2;++i){if(checkpoint(h,i)) return Status::Cancelled; std::swap(a[i],a[n-1-i]);} break;
    case Kind::Ring: {
        float sn=0,cs=1;
        const float step=2*pi*e.a/rate, ds=std::sin(step), dc=std::cos(step);
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            a[i]*=(1-e.b)+e.b*sn;
            const float next=sn*dc+cs*ds; cs=cs*dc-sn*ds; sn=next;
            if((i&1023)==1023){const float norm=std::hypot(sn,cs); if(norm>0){sn/=norm;cs/=norm;}}
        } break;
    }
    case Kind::Echo: {
        const auto delay=std::max<std::size_t>(1,samples_ms(e.a,rate));
        for(std::size_t i=delay;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled; a[i]+=e.b*a[i-delay];} break;
    }
    case Kind::Rate: {
        if(!n || e.a==1) break;
        // Linear varispeed remains a lightweight/lo-fi effect. Downsampling the
        // engine rate itself uses the separately anti-aliased resampler.
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled; s.data[i]=a[i];}
        x.count=static_cast<std::size_t>(std::ceil(static_cast<double>(n)/e.a));
        for(std::size_t i=0;i<x.count;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const float p=std::min(static_cast<float>(i)*e.a,static_cast<float>(n-1));
            const auto k=static_cast<std::size_t>(p);
            const auto l=std::min(k+1,n-1);
            a[i]=s.data[k]+(p-static_cast<float>(k))*(s.data[l]-s.data[k]);
        } break;
    }
    case Kind::Crop: {
        const auto first=crop_first(n,e.a),last=crop_last(n,e.b);
        x.count=last-first;
        for(std::size_t i=0;i<x.count;++i){if(checkpoint(h,i)) return Status::Cancelled; a[i]=a[first+i];} break;
    }
    case Kind::Lowpass:
    case Kind::Highpass: {
        // One-pole filter, matched exponential pole; deterministic reset per take.
        const float pole=std::exp(-2*pi*e.a/rate); float z=0;
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const float in=a[i]; z+=(1-pole)*(in-z);
            a[i]=e.kind==Kind::Lowpass ? z : in-z;
        } break;
    }
    case Kind::Allpass: {
        float previousIn=0,previousOut=0;
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const float in=a[i],out=e.a*in+previousIn-e.a*previousOut;
            previousIn=in; previousOut=out; a[i]=in+(out-in)*e.b;
        } break;
    }
    case Kind::PeakEq: {
        const float A=std::pow(10.f,e.b/40.f),w=2*pi*e.a/rate,alpha=std::sin(w)/(2*e.c);
        const float scale=1/(1+alpha/A);
        const float b0=(1+alpha*A)*scale,b1=-2*std::cos(w)*scale,b2=(1-alpha*A)*scale;
        const float a1=b1,a2=(1-alpha/A)*scale;
        float z1=0,z2=0;
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const float in=a[i],out=b0*in+z1; z1=b1*in-a1*out+z2; z2=b2*in-a2*out; a[i]=out;
        } break;
    }
    case Kind::WaveShape: {
        // Rational saturator, with a numerically safe branch for large inputs.
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const float in=a[i],v=in*e.a;
            const float wet=std::isfinite(v) ? v/(1+std::abs(v)) : std::copysign(1.f,in);
            a[i]=in*(1-e.b)+wet*e.b;
        } break;
    }
    case Kind::Repeat:
    case Kind::PingPong: {
        const auto passes=static_cast<std::size_t>(e.a);
        if(!n||passes==1)break;
        float gain=1.f;
        // Preserve the original until all passes have been copied.
        for(std::size_t p=1;p<passes;++p){
            gain*=e.b;
            const bool backwards=e.kind==Kind::PingPong&&(p&1u);
            for(std::size_t i=0;i<n;++i){
                if(checkpoint(h,i))return Status::Cancelled;
                a[p*n+i]=a[backwards?n-1-i:i]*gain;
            }
        }
        x.count=n*passes;
        const auto fade=samples_ms(e.c,rate);
        for(std::size_t p=0;p<passes;++p){
            if(cancelled(h))return Status::Cancelled;
            const auto rc=edge_fades(a+p*n,n,fade,p!=0,p+1<passes,h);
            if(rc!=Status::Ok)return rc;
        }
        break;
    }
    case Kind::Stutter: {
        const auto slice=std::max<std::size_t>(1,samples_ms(e.a,rate));
        const auto repeats=static_cast<std::size_t>(e.b);
        if(repeats==1||n<=slice)break;
        const auto group=slice*repeats;
        for(std::size_t base=0;base<n;base+=group){
            if(cancelled(h))return Status::Cancelled;
            const auto end=std::min(n,base+group);
            // The first slice in each group remains intact until all copies are made.
            for(std::size_t i=base+slice;i<end;++i){
                if(checkpoint(h,i))return Status::Cancelled;
                a[i]=a[base+(i-base)%slice];
            }
        }
        const auto fade=samples_ms(e.c,rate);
        for(std::size_t start=0;start<n;start+=slice){
            if(cancelled(h))return Status::Cancelled;
            const auto len=std::min(slice,n-start);
            const auto rc=edge_fades(a+start,len,fade,start!=0,start+len<n,h);
            if(rc!=Status::Ok)return rc;
        }
        break;
    }
    case Kind::Slice: {
        const auto divisions=static_cast<std::size_t>(e.a),idx=static_cast<std::size_t>(e.b);
        if(divisions==1)break;
        const auto begin=slice_boundary(n,idx-1,divisions),end=slice_boundary(n,idx,divisions);
        x.count=end-begin;
        for(std::size_t i=0;i<x.count;++i){
            if(checkpoint(h,i))return Status::Cancelled;
            a[i]=a[begin+i];
        }
        const auto rc=edge_fades(a,x.count,samples_ms(e.c,rate),true,true,h);
        if(rc!=Status::Ok)return rc;
        break;
    }
    case Kind::Shuffle: {
        const auto slice=std::max<std::size_t>(1,samples_ms(e.a,rate));
        const auto full=n/slice;
        if(full<2)break;
        uint32_t seed=static_cast<uint32_t>(e.b);
        // Fisher-Yates over equal-sized full slices, with the short final slice
        // left at the end. In-place swaps keep memory usage constant.
        for(std::size_t i=full-1;i>0;--i){
            if(cancelled(h))return Status::Cancelled;
            const auto j=static_cast<std::size_t>(random_next(seed))%(i+1);
            if(j==i)continue;
            for(std::size_t k=0;k<slice;++k){
                if(checkpoint(h,k))return Status::Cancelled;
                std::swap(a[i*slice+k],a[j*slice+k]);
            }
        }
        const auto fade=samples_ms(e.c,rate);
        for(std::size_t start=0;start<n;start+=slice){
            if(cancelled(h))return Status::Cancelled;
            const auto len=std::min(slice,n-start);
            const auto rc=edge_fades(a+start,len,fade,start!=0,start+len<n,h);
            if(rc!=Status::Ok)return rc;
        }
        break;
    }
    case Kind::Normalize: {
        float peak=0; for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled; peak=std::max(peak,std::abs(a[i]));}
        // Limit boost to +12 dB to avoid aggressively amplifying near silence.
        if(peak>0){const float g=std::min(4.f,e.a/peak); for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled; a[i]*=g;}}
        break;
    }
    }
    return Status::Ok;
}
}
bool supported_rate(unsigned r) noexcept {return r==48000 || r==32000 || r==24000 || r==16000 || r==12000 || r==8000;}
const Descriptor* descriptors(std::size_t& count) noexcept {count=sizeof(registry)/sizeof(registry[0]); return registry;}
const char* name(Kind k) noexcept {const auto* d=descriptor(k);return d?d->id:"unknown";}
void peak_limit(Buffer x,float ceiling) noexcept {
    if(!valid(x)||!std::isfinite(ceiling)) return;
    ceiling=std::clamp(ceiling,0.f,1.f); float peak=0;
    for(std::size_t i=0;i<x.count;++i){if(!std::isfinite(x.data[i])) x.data[i]=0; peak=std::max(peak,std::abs(x.data[i]));}
    const float g=peak>ceiling?ceiling/peak:1.f;
    for(std::size_t i=0;i<x.count;++i) x.data[i]*=g;
}
Status process(Buffer& x,Buffer s,const Effect* chain,std::size_t count,const Hooks& h,
               const TailConfig& tail,TailResult* result) noexcept {
    if(result)*result={};
    if(!valid(x)||(count&&!chain)||count>max_chain_nodes||
       !std::isfinite(tail.durationMs)||tail.durationMs<0||tail.durationMs>10000||
       !std::isfinite(tail.fadeMs)||tail.fadeMs<0||tail.fadeMs>10000) return Status::Invalid;
    // Keep a single decay window, so multiple echo nodes do not accumulate silence.
    // Append immediately before the first active feedback echo. Nodes later in the
    // chain deliberately see/process that window (including crop/reverse/varispeed).
    std::size_t tailNode=count;
    for(std::size_t j=0;j<count;++j){
        if(cancelled(h)) return Status::Cancelled;
        const auto e=chain[j]; const auto* d=descriptor(e.kind);
        if(!d) return Status::Invalid;
        if(e.bypass) continue;
        const float values[]={e.a,e.b,e.c};
        for(unsigned i=0;i<d->parameterCount;++i){
            const auto& p=d->parameters[i]; const auto v=values[i];
            const float maximum=p.nyquistBound?std::min(p.maximum,x.rate*0.49f):p.maximum;
            if(!std::isfinite(v)||v<p.minimum||v>maximum||(p.integer&&std::floor(v)!=v)) return Status::Invalid;
        }
        if(e.kind==Kind::Crop&&e.a>=e.b) return Status::Invalid;
        if(e.kind==Kind::Slice&&e.b>e.a) return Status::Invalid;
        if(e.kind==Kind::Rate&&e.a!=1&&(!valid(s)||s.rate!=x.rate||overlap(s,x))) return Status::Invalid;
        if(tailNode==count&&e.kind==Kind::Echo&&e.b!=0) tailNode=j;
    }
    const auto plan=[&](std::size_t extra) noexcept {
        std::size_t n=x.count;
        for(std::size_t j=0;j<count;++j){
            if(cancelled(h)) return Status::Cancelled;
            const auto e=chain[j];
            if(e.bypass) continue;
            if(j==tailNode&&n){
                if(extra>x.capacity-n) return Status::CapacityExceeded;
                n+=extra;
            }
            if(e.kind==Kind::Crop) n=crop_last(n,e.b)-crop_first(n,e.a);
            if(e.kind==Kind::Slice){
                const auto div=static_cast<std::size_t>(e.a),idx=static_cast<std::size_t>(e.b);
                n=slice_boundary(n,idx,div)-slice_boundary(n,idx-1,div);
            }
            if(e.kind==Kind::Repeat||e.kind==Kind::PingPong){
                const auto passes=static_cast<std::size_t>(e.a);
                if(n>x.capacity/passes)return Status::CapacityExceeded;
                n*=passes;
            }
            if(e.kind==Kind::Rate&&e.a!=1){
                if(n>s.capacity) return Status::CapacityExceeded;
                n=static_cast<std::size_t>(std::ceil(static_cast<double>(n)/e.a));
                if(n>x.capacity) return Status::CapacityExceeded;
            }
        }
        return Status::Ok;
    };
    // A chain that already exceeds capacity remains invalid. An optional tail
    // must not make an otherwise valid dry-length chain fail.
    auto rc=plan(0); if(rc!=Status::Ok) return rc;
    const auto requested=tailNode<count&&x.count?samples_ms(tail.durationMs,x.rate):0;
    std::size_t padded=requested;
    if(padded){
        rc=plan(padded);
        if(rc==Status::Cancelled) return rc;
        if(rc!=Status::Ok){
            // Search a bounded, previously validated fit. Rounding in crop can
            // make the exact optimum differ by a sample, but every chosen fit
            // has been preflighted and cannot overflow either buffer.
            std::size_t lo=0,hi=padded;
            while(hi-lo>1){
                const auto mid=lo+(hi-lo)/2;
                rc=plan(mid);
                if(rc==Status::Cancelled) return rc;
                if(rc==Status::Ok) lo=mid; else hi=mid;
            }
            padded=lo;
        }
    }
    rc=check_finite(x,h); if(rc!=Status::Ok) return rc;
    std::size_t applied=0;
    for(std::size_t j=0;j<count;++j){
        if(cancelled(h)) return Status::Cancelled;
        if(chain[j].bypass) continue;
        const auto before=x.count; const auto start=h.clockUs?h.clockUs(h.user):0;
        if(j==tailNode&&padded&&x.count){
            for(std::size_t i=0;i<padded;++i){
                if(checkpoint(h,i)) return Status::Cancelled;
                x.data[x.count+i]=0;
            }
            x.count+=padded; applied=padded;
        }
        rc=apply(x,s,chain[j],h);
        if(rc==Status::Ok) rc=check_finite(x,h);
        const auto elapsed=h.clockUs?h.clockUs(h.user)-start:0;
        if(h.nodeComplete) h.nodeComplete(h.user,{j,chain[j].kind,before,x.count,elapsed,h.clockUs!=nullptr,rc});
        if(rc!=Status::Ok) return rc;
    }
    // Fade the last part of the rendered take, bounded by inserted duration.
    // Later sample-edit nodes can rearrange or change the tail itself.
    const auto fade=std::min({applied,x.count,samples_ms(tail.fadeMs,x.rate)});
    for(std::size_t i=0;i<fade;++i){
        if(checkpoint(h,i)) return Status::Cancelled;
        const float gain=fade>1?static_cast<float>(i)/(fade-1):0.f;
        x.data[x.count-1-i]*=gain;
    }
    if(result)*result={requested,applied,fade};
    return Status::Ok;
}
Status trim(Buffer& x,const TrimConfig& c,TrimResult& result,const Hooks& h) noexcept {
    if(!valid(x)||!std::isfinite(c.minRms)||c.minRms<0||c.minRms>1||
       !std::isfinite(c.noiseMultiplier)||c.noiseMultiplier<1||c.noiseMultiplier>20||
       !std::isfinite(c.peakFraction)||c.peakFraction<=0||c.peakFraction>1||
       !std::isfinite(c.windowMs)||c.windowMs<1||c.windowMs>100||
       !std::isfinite(c.paddingMs)||c.paddingMs<0||c.paddingMs>1000||
       !std::isfinite(c.fadeMs)||c.fadeMs<0||c.fadeMs>100) return Status::Invalid;
    auto rc=check_finite(x,h); if(rc!=Status::Ok) return rc;
    result={};
    if(x.count==0){result.silent=true;return Status::Ok;}
    const auto length=x.count,win=std::max<std::size_t>(1,samples_ms(c.windowMs,x.rate));
    const auto rms=[&](std::size_t start,std::size_t end){
        float sum=0; for(std::size_t i=start;i<end;++i){const float v=std::clamp(x.data[i],-1.f,1.f);sum+=v*v;}
        return std::sqrt(sum/static_cast<float>(end-start));
    };
    float floor=INFINITY,peak=0;
    for(std::size_t i=0;i<length;i+=win){
        if(cancelled(h)) return Status::Cancelled;
        const float v=rms(i,std::min(i+win,length)); floor=std::min(floor,v); peak=std::max(peak,v);
    }
    const float threshold=std::max(c.minRms,std::min(floor*c.noiseMultiplier,peak*c.peakFraction));
    result.threshold=threshold;
    if(peak<threshold || peak==0){x.count=0;result.silent=true;return Status::Ok;}
    std::size_t first=length,last=0;
    for(std::size_t i=0;i<length;i+=win){
        if(cancelled(h)) return Status::Cancelled;
        const auto end=std::min(i+win,length);
        if(rms(i,end)>=threshold){first=std::min(first,i);last=end;}
    }
    if(first==length){x.count=0;result.silent=true;return Status::Ok;}
    const auto pad=samples_ms(c.paddingMs,x.rate);
    first=first>pad?first-pad:0; last=std::min(length,last+pad);
    result.first=first;result.last=last;
    x.count=last-first;
    for(std::size_t i=0;i<x.count;++i){if(checkpoint(h,i)) return Status::Cancelled; x.data[i]=x.data[first+i];}
    const auto fade=std::min(x.count/2,samples_ms(c.fadeMs,x.rate));
    for(std::size_t i=0;i<fade;++i){const float g=fade>1?static_cast<float>(i)/(fade-1):0.f; x.data[i]*=g; x.data[x.count-1-i]*=g;}
    return Status::Ok;
}
Status resample(const Buffer& in,Buffer& out,unsigned target,ResamplerWorkspace& work,const Hooks& h) noexcept {
    // Import may use non-native rates (e.g. 44.1 kHz). Chain processing is still
    // restricted to supported_rate(); only SRC accepts arbitrary source rates.
    if(!in.data||in.count>in.capacity||in.capacity>max_buffer_samples||in.rate<8000||in.rate>192000||
       !valid(out)||!supported_rate(target)||overlap(in,out)||in.rate>6u*target||target>6u*in.rate) return Status::Invalid;
    // Integer calculation gives a deterministic rounded-up output length.
    const std::size_t n=(static_cast<uint64_t>(in.count)*target+in.rate-1)/in.rate;
    if(n>out.capacity) return Status::CapacityExceeded;
    auto rc=check_finite(in,h); if(rc!=Status::Ok) return rc;
    if(!n){out.count=0;out.rate=target;return Status::Ok;}
    if(target==in.rate){
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled;out.data[i]=in.data[i];}
    }else{
        constexpr int half=ResamplerWorkspace::taps/2;
        const float cutoff=0.45f*std::min(1.f,static_cast<float>(target)/in.rate);
        for(unsigned p=0;p<ResamplerWorkspace::phases;++p){
            if(cancelled(h)) return Status::Cancelled;
            float sum=0; const float frac=static_cast<float>(p)/ResamplerWorkspace::phases;
            for(unsigned k=0;k<ResamplerWorkspace::taps;++k){
                const float t=static_cast<int>(k)-half+1-frac;
                const float arg=2*pi*cutoff*t;
                const float sinc=std::abs(arg)<1.e-6f?1.f:std::sin(arg)/arg;
                const float window=0.5f+0.5f*std::cos(pi*t/half);
                work.kernel[p][k]=2*cutoff*sinc*window;sum+=work.kernel[p][k];
            }
            for(unsigned k=0;k<ResamplerWorkspace::taps;++k) work.kernel[p][k]/=sum;
        }
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const auto pos=static_cast<uint64_t>(i)*in.rate;
            const int center=static_cast<int>(pos/target);
            const unsigned p=static_cast<unsigned>((pos%target)*ResamplerWorkspace::phases/target);
            float sum=0;
            for(unsigned k=0;k<ResamplerWorkspace::taps;++k){
                const int idx=std::clamp(center+static_cast<int>(k)-half+1,0,static_cast<int>(in.count)-1);
                sum+=in.data[idx]*work.kernel[p][k];
            }
            if(!std::isfinite(sum)) return Status::NonFinite;
            out.data[i]=sum;
        }
    }
    out.rate=target;out.count=n;return Status::Ok;
}
Status pcm16_to_float(const int16_t* input,std::size_t n,Buffer& out,unsigned rate) noexcept {
    if(!valid(out)||!supported_rate(rate)||(n&&!input)) return Status::Invalid;
    if(n>out.capacity) return Status::CapacityExceeded;
    for(std::size_t i=0;i<n;++i) out.data[i]=input[i]/32768.f;
    out.rate=rate;out.count=n;return Status::Ok;
}
Status float_to_pcm16(const Buffer& in,int16_t* out,std::size_t cap,float ceiling) noexcept {
    if(!valid(in)||(in.count&&!out)||!std::isfinite(ceiling)||ceiling<0||ceiling>1) return Status::Invalid;
    if(in.count>cap) return Status::CapacityExceeded;
    for(std::size_t i=0;i<in.count;++i){
        if(!std::isfinite(in.data[i])) return Status::NonFinite;
    }
    for(std::size_t i=0;i<in.count;++i){
        const float v=std::clamp(in.data[i],-ceiling,ceiling);
        out[i]=static_cast<int16_t>(std::clamp(std::lround(v*32768.f),-32768L,32767L));
    }
    return Status::Ok;
}
}

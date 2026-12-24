#include "engine.hpp"
#include "fft.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <numeric>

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
    {Kind::PingPong,"pingPong","sample",1,3,{{"passes","",1,8,2,false,true},{"decay","ratio",0,1,1,false},{"fadeMs","ms",0,20,3,false}},true,true},
    {Kind::HardClip,"hardClip","distortion",1,2,{{"drive","x",1,20,4,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Bitcrusher,"bitcrusher","distortion",1,3,{{"bits","",1,16,6,false,true},{"drive","x",1,8,1,false},{"mix","ratio",0,1,1,false}},false,false},
    {Kind::RateReduce,"rateReduce","distortion",1,2,{{"targetHz","Hz",50,48000,3000,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Wavefolder,"wavefolder","distortion",1,3,{{"drive","x",1,16,3,false},{"bias","linear",-1,1,0,false},{"mix","ratio",0,1,1,false}},false,false},
    {Kind::Rectifier,"rectifier","distortion",1,2,{{"fullWave","ratio",0,1,1,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Slew,"slew","distortion",1,2,{{"riseMs","ms",0.05f,50,1,false},{"mix","ratio",0,1,1,false},unused},false,false},
    {Kind::Chebyshev,"chebyshev","distortion",1,3,{{"order","",2,5,3,false,true},{"drive","x",1,4,1,false},{"mix","ratio",0,1,0.5f,false}},false,false},
    {Kind::Bias,"bias","utility",1,1,{{"offset","linear",-1,1,0,false},unused,unused},false,false},
    {Kind::Bandpass,"bandpass","filter",1,2,{{"frequencyHz","Hz",20,20000,1000,true},{"q","",0.1f,12,2,false},unused},false,false},
    {Kind::Notch,"notch","filter",1,2,{{"frequencyHz","Hz",20,20000,1000,true},{"q","",0.1f,12,2,false},unused},false,false},
    {Kind::LowShelf,"lowShelf","filter",1,2,{{"frequencyHz","Hz",20,20000,300,true},{"gainDb","dB",-24,24,6,false},unused},false,false},
    {Kind::HighShelf,"highShelf","filter",1,2,{{"frequencyHz","Hz",20,20000,2000,true},{"gainDb","dB",-24,24,6,false},unused},false,false},
    {Kind::DCBlock,"dcBlock","utility",1,1,{{"frequencyHz","Hz",5,100,20,true},unused,unused},false,false},
    {Kind::Tremolo,"tremolo","modulation",1,2,{{"frequencyHz","Hz",0.1f,40,8,false},{"depth","ratio",0,1,0.8f,false},unused},false,false},
    {Kind::Chorus,"chorus","modulation",1,3,{{"frequencyHz","Hz",0.1f,10,0.8f,false},{"depthMs","ms",0,10,4,false},{"mix","ratio",0,1,0.5f,false}},false,false},
    {Kind::Vibrato,"vibrato","modulation",1,3,{{"frequencyHz","Hz",0.1f,15,5,false},{"depthMs","ms",0,10,3,false},{"mix","ratio",0,1,1,false}},false,false},
    {Kind::Flanger,"flanger","modulation",1,3,{{"frequencyHz","Hz",0.1f,10,0.5f,false},{"depthMs","ms",0,5,2,false},{"feedback","ratio",-0.8f,0.8f,0.5f,false}},false,false},
    {Kind::Phaser,"phaser","modulation",1,3,{{"frequencyHz","Hz",0.1f,10,0.5f,false},{"depth","ratio",0,1,0.9f,false},{"mix","ratio",0,1,0.5f,false}},false,false},
    {Kind::Comb,"comb","filter",1,3,{{"delayMs","ms",1,100,8,false},{"feedback","ratio",-0.85f,0.85f,0.7f,false},{"mix","ratio",0,1,0.5f,false}},true,false},
    {Kind::Diffusion,"diffusion","reverb",1,3,{{"delayMs","ms",1,100,23,false},{"coefficient","ratio",-0.85f,0.85f,0.65f,false},{"mix","ratio",0,1,1,false}},true,false},
    {Kind::Reverb,"reverb","reverb",1,3,{{"size","x",0.5f,2,1,false},{"decaySeconds","s",0.1f,4,1.2f,false},{"mix","ratio",0,1,0.35f,false}},true,false},
    {Kind::Gate,"gate","dynamics",1,3,{{"thresholdDb","dB",-70,0,-36,false},{"attackMs","ms",0.1f,100,3,false},{"releaseMs","ms",1,500,80,false}},false,false},
    {Kind::Compressor,"compressor","dynamics",1,3,{{"thresholdDb","dB",-60,0,-18,false},{"ratio","x",1,20,4,false},{"releaseMs","ms",5,500,80,false}},false,false},
    {Kind::Limiter,"limiter","dynamics",2,3,{{"thresholdDb","dB",-40,0,-6,false},{"releaseMs","ms",5,500,60,false},{"makeupDb","dB",-12,24,0,false}},false,false},
    {Kind::Transient,"transient","dynamics",1,3,{{"amount","ratio",-1,1,0.5f,false},{"attackMs","ms",0.1f,20,2,false},{"releaseMs","ms",5,200,30,false}},false,false},
    {Kind::Fade,"fade","utility",1,2,{{"fadeInMs","ms",0,1000,10,false},{"fadeOutMs","ms",0,1000,100,false},unused},false,true},
    {Kind::TimeStretch,"timeStretch","granular",1,3,{{"ratio","x",0.5f,4,1.5f,false},{"grainMs","ms",10,200,40,false},{"pitchRatio","x",0.5f,2,1,false}},true,true},
    {Kind::PitchShift,"pitchShift","granular",1,3,{{"semitones","st",-12,12,-5,false},{"grainMs","ms",10,200,40,false},{"mix","ratio",0,1,1,false}},false,true},
    {Kind::GrainCloud,"grainCloud","granular",1,3,{{"spreadMs","ms",0,1000,120,false},{"grainMs","ms",10,200,65,false},{"pitchRatio","x",0.5f,2,0.8f,false}},false,true},
    {Kind::GrainFreeze,"grainFreeze","granular",1,3,{{"position","ratio",0,1,0.5f,false},{"grainMs","ms",10,200,80,false},{"durationSeconds","s",0.1f,3,1.5f,false}},true,true},
    {Kind::PaulStretch,"paulStretch","spectral",1,3,{{"ratio","x",1,64,2,false},{"windowMs","ms",20,350,160,false},{"smear","ratio",0,1,0.2f,false}},true,true},
    {Kind::SpectralFreeze,"spectralFreeze","spectral",1,3,{{"position","ratio",0,1,0.5f,false},{"windowMs","ms",20,350,140,false},{"durationSeconds","s",0.1f,12,3,false}},true,true},
    {Kind::SpectralSmear,"spectralSmear","spectral",1,3,{{"decayMs","ms",10,2000,240,false},{"windowMs","ms",20,350,55,false},{"mix","ratio",0,1,0.7f,false}},true,true},
    {Kind::FormantShift,"formantShift","spectral",1,3,{{"semitones","st",-12,12,-4,false},{"windowMs","ms",20,350,85,false},{"mix","ratio",0,1,1,false}},false,true},
    {Kind::Wsola,"wsola","pitch",1,3,{{"ratio","x",0.5f,4,1.5f,false},{"semitones","st",-12,12,0,false},{"grainMs","ms",20,100,40,false}},true,true},
    {Kind::PhaseVocoder,"phaseVocoder","spectral",1,3,{{"ratio","x",0.5f,4,1.5f,false},{"windowMs","ms",20,350,85,false},{"transientReset","ratio",0,1,0.5f,false}},true,true},
    {Kind::EventShuffle,"eventShuffle","sample",1,3,{{"sensitivity","ratio",0,1,0.65f,false},{"minSliceMs","ms",20,400,75,false},{"seed","",1,65535,1,false,true}},false,true},
    {Kind::EventRepeat,"eventRepeat","sample",1,3,{{"sensitivity","ratio",0,1,0.65f,false},{"minSliceMs","ms",20,400,75,false},{"repeats","",1,4,2,false,true}},true,true},
    {Kind::EventStutter,"eventStutter","sample",1,3,{{"sensitivity","ratio",0,1,0.65f,false},{"minSliceMs","ms",20,400,75,false},{"repeats","",1,12,3,false,true}},false,true},
    {Kind::EventReverse,"eventReverse","sample",1,3,{{"sensitivity","ratio",0,1,0.65f,false},{"minSliceMs","ms",20,400,75,false},{"mix","ratio",0,1,1,false}},false,true},
    {Kind::Vocoder,"vocoder","voice",1,11,{{"bands","",4,24,12,false,true},{"carrierHz","Hz",40,600,110,false},{"carrier","",0,3,0,false,true},{"spreadCents","cent",0,100,0,false},{"attackMs","ms",1,100,6,false},{"releaseMs","ms",5,500,65,false},{"formantSt","st",-24,24,0,false},{"bandwidth","x",0.5f,2,1,false},{"unvoiced","ratio",0,1,0.3f,false},{"freeze","ratio",0,1,0,false},{"reverseBands","ratio",0,1,0,false}},false,false}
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
// Fused cancellable sample map: validate written samples in the same pass.
template<class F> Status transform(Buffer& x,const Hooks& h,F&& f) noexcept {
    for(std::size_t i=0;i<x.count;++i){
        if(checkpoint(h,i))return Status::Cancelled;
        const float v=f(x.data[i],i);
        if(!std::isfinite(v))return Status::NonFinite;
        x.data[i]=v;
    }
    return Status::Ok;
}
float wet_mix(float dry,float wet,float mix) noexcept {
    return (1.f-mix)*dry+mix*wet;
}
float ring_sample(float v,float o,float mix,bool ring) noexcept {
    return v*((1-mix)+mix*(ring?o:(o+1.f)*.5f));
}
float shape_sample(float in,float drive,float mix) noexcept {
    const float v=in*drive,wet=std::isfinite(v)?v/(1+std::abs(v)):std::copysign(1.f,in);
    return wet_mix(in,wet,mix);
}
float fold_sample(float v,float drive,float bias,float mix) noexcept {
    const float in=std::clamp(v,-8.f,8.f)*drive+bias;
    const float phase=(in+1)*.25f,frac=phase-std::floor(phase);
    return wet_mix(v,1.f-4.f*std::abs(frac-.5f),mix);
}
float crush_sample(float v,int levels,float step,float drive,float mix) noexcept {
    const float in=std::clamp(v*drive,-1.f,1.f);
    const float q=levels?std::copysign(static_cast<int>(std::abs(in)*levels+.5f)*step,in):
        (in==0?0.f:std::copysign(1.f,in));
    return wet_mix(v,q,mix);
}
float rect_sample(float v,float full,float mix) noexcept {
    return wet_mix(v,wet_mix(std::max(0.f,v),std::abs(v),full),mix);
}
float db_amp(float db) noexcept {return std::pow(10.f,db*.05f);}
float smooth_coeff(float ms,unsigned rate) noexcept {return std::exp(-1000.f/(ms*rate));}
struct Oscillator {
    float sn=0,cs=1,ds,dc;
    unsigned tick=0;
    Oscillator(float hz,unsigned rate){set(hz,rate);}
    void set(float hz,unsigned rate) noexcept {ds=std::sin(2*pi*hz/rate);dc=std::cos(2*pi*hz/rate);}
    float next() noexcept {
        const float out=sn,next=sn*dc+cs*ds;
        cs=cs*dc-sn*ds;sn=next;
        if((++tick&1023u)==0){const float length=std::hypot(sn,cs);if(length>0){sn/=length;cs/=length;}}
        return out;
    }
};
struct Biquad {
    float b0=1,b1=0,b2=0,a1=0,a2=0,z1=0,z2=0;
    float run(float in) noexcept {
        const float out=b0*in+z1;
        z1=b1*in-a1*out+z2;z2=b2*in-a2*out;
        return out;
    }
};
Biquad make_biquad(Effect e,unsigned rate) noexcept {
    const float w=2*pi*e.a/rate,co=std::cos(w),si=std::sin(w);
    float b0=1,b1=0,b2=0,a0=1,a1=0,a2=0;
    if(e.kind==Kind::PeakEq){
        const float A=std::pow(10.f,e.b/40.f),alpha=si/(2*e.c);
        b0=1+alpha*A;b1=-2*co;b2=1-alpha*A;
        a0=1+alpha/A;a1=b1;a2=1-alpha/A;
    }else if(e.kind==Kind::Bandpass||e.kind==Kind::Notch){
        const float alpha=si/(2*e.b);
        if(e.kind==Kind::Bandpass){b0=alpha;b1=0;b2=-alpha;}
        else{b0=1;b1=-2*co;b2=1;}
        a0=1+alpha;a1=-2*co;a2=1-alpha;
    }else{
        // RBJ shelf, slope S=1. Coefficients computed once, not per sample.
        const float A=std::pow(10.f,e.b/40.f),t=std::sqrt(2*A)*si;
        if(e.kind==Kind::LowShelf){
            b0=A*((A+1)-(A-1)*co+t);b1=2*A*((A-1)-(A+1)*co);b2=A*((A+1)-(A-1)*co-t);
            a0=(A+1)+(A-1)*co+t;a1=-2*((A-1)+(A+1)*co);a2=(A+1)+(A-1)*co-t;
        }else{
            b0=A*((A+1)+(A-1)*co+t);b1=-2*A*((A-1)+(A+1)*co);b2=A*((A+1)+(A-1)*co-t);
            a0=(A+1)-(A-1)*co+t;a1=2*((A-1)-(A+1)*co);a2=(A+1)-(A-1)*co-t;
        }
    }
    const float inv=1.f/a0;
    return {b0*inv,b1*inv,b2*inv,a1*inv,a2*inv,0,0};
}
struct DelayLine {
    float* data=nullptr;std::size_t size=0,pos=0;
    float delayed() const noexcept {return data[pos];}
    float read(float delay) const noexcept {
        const auto whole=static_cast<std::size_t>(delay);
        const auto j=pos>=whole?pos-whole:size+pos-whole;
        const auto k=j?j-1:size-1;
        const float frac=delay-static_cast<float>(whole);
        return (1-frac)*data[j]+frac*data[k];
    }
    void push(float v) noexcept {data[pos]=v;if(++pos==size)pos=0;}
    float comb(float in,float feedback) noexcept {const float out=delayed();push(in+feedback*out);return out;}
    float allpass(float in,float g) noexcept {const float out=delayed()-g*in;push(in+g*out);return out;}
};
constexpr float reverb_delays[]={29.7f,37.1f,41.1f,43.7f,5.0f,1.7f};
float mod_base(Effect e) noexcept {
    return e.kind==Kind::Chorus?15.f:(e.kind==Kind::Vibrato?e.b+1.f:e.b+.25f);
}
std::size_t local_workspace(Effect e,unsigned rate) noexcept {
    switch(e.kind){
    case Kind::Chorus:case Kind::Vibrato:case Kind::Flanger:
        if(e.kind!=Kind::Flanger&&e.c==0)return 0;
        return samples_ms(mod_base(e)+e.b,rate)+3;
    case Kind::Comb:case Kind::Diffusion:
        return e.c==0?0:std::max<std::size_t>(1,samples_ms(e.a,rate));
    case Kind::Reverb: {
        if(e.c==0)return 0;
        std::size_t size=0;for(float ms:reverb_delays)size+=std::max<std::size_t>(1,samples_ms(ms*e.a,rate));
        return size;
    }
    default:return 0;
    }
}
bool granular(Effect e) noexcept {
    return (e.kind==Kind::TimeStretch&&(e.a!=1||e.c!=1)) ||
           (e.kind==Kind::PitchShift&&e.a!=0&&e.c!=0) ||
           (e.kind==Kind::GrainCloud&&(e.a!=0||e.c!=1)) || e.kind==Kind::GrainFreeze;
}
bool active_parameter(Effect e,unsigned p,float base) noexcept {
    for(unsigned j=0;j<e.modulationCount;++j)if(e.modulation[j].parameter==p)
        return e.modulation[j].from!=0||e.modulation[j].to!=0;
    return base!=0;
}
bool spectral_kind(Kind k) noexcept {
    return k==Kind::PaulStretch||k==Kind::SpectralFreeze||k==Kind::SpectralSmear||k==Kind::FormantShift||k==Kind::PhaseVocoder;
}
bool spectral(Effect e) noexcept {
    return e.kind==Kind::PaulStretch||e.kind==Kind::SpectralFreeze||(e.kind==Kind::PhaseVocoder&&e.a!=1)||
        (e.kind==Kind::SpectralSmear&&active_parameter(e,2,e.c))||
        (e.kind==Kind::FormantShift&&active_parameter(e,0,e.a)&&active_parameter(e,2,e.c));
}
unsigned fft_size(Effect e,unsigned rate) noexcept {
    const auto want=samples_ms(e.b,rate);
    unsigned n=256;
    while(n<8192&&want>n+n/2)n*=2;
    return n;
}
bool spectral_copy(Effect e) noexcept {
    // A fixed freeze spectrum is analyzed once before overwriting the take.
    return e.kind!=Kind::SpectralFreeze||e.modulationCount!=0;
}
std::size_t spectral_workspace(Effect e,unsigned rate,std::size_t input) noexcept {
    const auto n=fft_size(e,rate),bins=n/2+1;
    return (spectral_copy(e)?input:0)+4*n+bins+(e.kind==Kind::PhaseVocoder?3*bins:0)+
           (e.kind==Kind::SpectralSmear||e.kind==Kind::FormantShift?bins:0)+
           (e.kind==Kind::FormantShift?bins+1:0);
}
std::size_t spectral_length(Effect e,unsigned rate,std::size_t n) noexcept {
    if(!n)return 0;
    if(e.kind==Kind::PaulStretch||e.kind==Kind::PhaseVocoder||e.kind==Kind::Wsola)return static_cast<std::size_t>(std::ceil(n*static_cast<double>(e.a)));
    if(e.kind==Kind::SpectralFreeze)return samples_ms(e.c*1000.f,rate);
    return n;
}
bool wsola_active(Effect e) noexcept {
    return e.kind==Kind::Wsola&&(e.a!=1||active_parameter(e,1,e.b));
}
std::size_t wsola_hop(Effect e,unsigned rate,std::size_t n) noexcept {
    return std::max<std::size_t>(1,std::min(samples_ms(e.c,rate)/2,std::max<std::size_t>(1,n/2)));
}
unsigned wsola_stride(unsigned rate) noexcept {return std::max(1u,rate/4000u);}
std::size_t wsola_points(Effect e,unsigned rate,std::size_t n) noexcept {
    const auto stride=wsola_stride(rate);
    return (wsola_hop(e,rate,n)+stride-1)/stride;
}
bool event_kind(Kind k) noexcept {
    return k==Kind::EventShuffle||k==Kind::EventRepeat||k==Kind::EventStutter||k==Kind::EventReverse;
}
bool event_active(Effect e) noexcept {
    return e.kind==Kind::EventShuffle||
           ((e.kind==Kind::EventRepeat||e.kind==Kind::EventStutter)&&e.c!=1)||
           (e.kind==Kind::EventReverse&&active_parameter(e,2,e.c));
}
std::size_t event_workspace(Effect e,std::size_t n) noexcept {
    // All maps have fixed bounded storage. Only variable-length shuffle needs
    // a source copy; reverse automation stores one evaluated mix per slice.
    return max_event_slices+1+(e.kind==Kind::EventShuffle?n+max_event_slices:
        e.kind==Kind::EventReverse&&e.modulationCount?max_event_slices:0);
}
std::size_t required_workspace(Effect e,unsigned rate,std::size_t n) noexcept {
    return n ? (event_active(e)?event_workspace(e,n):spectral(e)?spectral_workspace(e,rate,n):wsola_active(e)?n+3*wsola_points(e,rate,n):granular(e)?n:local_workspace(e,rate)) : 0;
}
std::size_t grain_length(Effect e,unsigned rate,std::size_t n) noexcept {
    if(!n)return 0;
    if(e.kind==Kind::TimeStretch)return static_cast<std::size_t>(std::ceil(n*static_cast<double>(e.a)));
    if(e.kind==Kind::GrainFreeze)return samples_ms(e.c*1000.f,rate);
    return n;
}
float interpolate(const float* a,std::size_t n,float p) noexcept {
    p=std::clamp(p,0.f,static_cast<float>(n-1));
    const auto k=static_cast<std::size_t>(p);
    const float f=p-static_cast<float>(k);
    if(f==0||k+1>=n)return a[k];
    return a[k]+f*(a[k+1]-a[k]);
}
// Two overlapping grains, complementary linear windows, no window table or
// output accumulation buffer. Random positions are deterministic per render.
Status grain_render(Buffer& x,Buffer scratch,Effect e,const Hooks& h) noexcept {
    const auto n=x.count;
    if(!n||!granular(e))return Status::Ok;
    auto* src=scratch.data;
    for(std::size_t i=0;i<n;++i){if(checkpoint(h,i))return Status::Cancelled;src[i]=x.data[i];}
    const auto out=grain_length(e,x.rate,n);
    const float pitch=e.kind==Kind::PitchShift?std::exp2(e.a/12.f):e.kind==Kind::GrainFreeze?1.f:e.c;
    const auto desiredHop=std::max<std::size_t>(1,samples_ms(e.b,x.rate)/2);
    const auto hop=std::max<std::size_t>(1,std::min(desiredHop,static_cast<std::size_t>((n-1)/(2.f*pitch))));
    const float stretch=e.kind==Kind::TimeStretch?e.a:1.f;
    const float sourceSpan=2.f*hop*pitch;
    const float maxStart=std::max(0.f,static_cast<float>(n-1)-sourceSpan);
    const float invHop=1.f/hop;
    uint32_t seed=0x5beef123u;
    const auto start=[&](float base) noexcept {
        float center=e.kind==Kind::GrainFreeze?e.a*(n-1):base/stretch+hop/stretch;
        if(e.kind==Kind::GrainCloud){
            const float random=static_cast<float>(random_next(seed)>>8)*(1.f/16777216.f);
            center+=(2.f*random-1.f)*e.a*x.rate/1000.f;
        }
        return std::clamp(center-sourceSpan*.5f,0.f,maxStart);
    };
    float prev=start(-static_cast<float>(hop));
    if(e.kind!=Kind::GrainFreeze&&e.kind!=Kind::GrainCloud)prev=-static_cast<float>(hop)*pitch;
    for(std::size_t base=0;base<out;base+=hop){
        if(cancelled(h))return Status::Cancelled;
        const float curr=start(static_cast<float>(base));
        const auto len=std::min(hop,out-base);
        for(std::size_t j=0;j<len;++j){
            if(checkpoint(h,j))return Status::Cancelled;
            const float pos=j*pitch,w=j*invHop;
            const float a=interpolate(src,n,prev+hop*pitch+pos);
            const float b=interpolate(src,n,curr+pos);
            float v=wet_mix(a,b,w);
            if(e.kind==Kind::PitchShift)v=wet_mix(src[base+j],v,e.c);
            if(!std::isfinite(v))return Status::NonFinite;
            x.data[base+j]=v;
        }
        prev=curr;
    }
    x.count=out;
    return Status::Ok;
}
// A lane is evaluated at approximately 1 kHz. Continuous controls interpolate
// between adjacent ticks; discontinuous waveforms explicitly hold values.
float mod_hash(uint32_t seed,uint32_t index) noexcept {
    uint32_t h=seed^(index*0x9e3779b9u);h^=h>>16;h*=0x7feb352du;h^=h>>15;h*=0x846ca68bu;h^=h>>16;
    return static_cast<float>(h>>8)*(1.f/16777216.f);
}
float mod_curve(float t,ModCurve curve) noexcept {
    switch(curve){case ModCurve::Smooth:return t*t*(3-2*t);
    case ModCurve::Exponential:return t*t;default:return t;}
}
struct ModState {
    const ModLane* lane=nullptr;
    float current=0,target=0,step=0,env=0,attack=0,release=0;
    unsigned segment=0;
    float evaluate(std::size_t sample,std::size_t length,unsigned rate) noexcept {
        const auto& m=*lane;float u=0;
        if(m.source==ModSource::Follower)u=std::clamp(env*m.sensitivity,0.f,1.f);
        else if(m.source==ModSource::Envelope){
            const float p=length>1?static_cast<float>(sample)/(length-1):0;
            while(segment+1<m.pointCount-1&&p>m.points[segment+1].time)++segment;
            const auto a=m.points[segment],b=m.points[segment+1];
            const float t=std::clamp((p-a.time)/(b.time-a.time),0.f,1.f);
            u=wet_mix(a.value,b.value,mod_curve(t,m.curve));
        }else{
            const float cycle=static_cast<float>(sample)*m.frequencyHz/rate;
            const auto index=static_cast<uint32_t>(cycle);
            const float t=cycle-index;
            switch(m.source){
            case ModSource::Sine:u=.5f-.5f*std::cos(2*pi*t);break;
            case ModSource::Triangle:u=1.f-std::abs(2*t-1.f);break;
            case ModSource::Saw:u=t;break;
            case ModSource::Square:u=t<.5f?0.f:1.f;break;
            case ModSource::RandomHold:u=mod_hash(m.seed,index);break;
            case ModSource::RandomSmooth:u=wet_mix(mod_hash(m.seed,index),mod_hash(m.seed,index+1),mod_curve(t,ModCurve::Smooth));break;
            default:break;
            }
        }
        return wet_mix(m.from,m.to,std::clamp(u,0.f,1.f));
    }
    bool stepped() const noexcept {
        return lane->source==ModSource::Square||lane->source==ModSource::RandomHold||lane->source==ModSource::Saw;
    }
};
struct ModRuntime {
    Effect values; ModState states[max_parameters]{};
    unsigned rate; std::size_t length,next=0;
    bool tick=false;
    ModRuntime(Effect e,unsigned r,std::size_t n) noexcept:values(e),rate(r),length(n){
        for(unsigned j=0;j<e.modulationCount;++j){
            auto& s=states[j];s.lane=&e.modulation[j];
            if(s.lane->source==ModSource::Follower){
                s.attack=smooth_coeff(s.lane->attackMs,r);s.release=smooth_coeff(s.lane->releaseMs,r);
            }
        }
    }
    Effect& at(std::size_t i,float input) noexcept {
        tick=i==next;
        if(tick)next=std::min(length-1,i+std::max(1u,rate/1000u));
        for(unsigned j=0;j<values.modulationCount;++j){
            auto& s=states[j];const auto& m=*s.lane;
            // Each detector sees the node's pre-effect input, not its wet output.
            if(m.source==ModSource::Follower){
                const float v=std::min(1.f,std::abs(input));
                s.env=v+(v>s.env?s.attack:s.release)*(s.env-v);
            }
            if(tick){
                if(i==0)s.current=s.evaluate(i,length,rate);
                else s.current=s.target;
                if(s.stepped()){
                    s.current=s.evaluate(i,length,rate);s.target=s.current;s.step=0;
                }else if(m.source==ModSource::Follower){
                    s.target=s.evaluate(i,length,rate);
                    s.step=next>i?(s.target-s.current)/static_cast<float>(next-i):0.f;
                }else{
                    // Exact tick value, including last sample, independent of accumulated rounding.
                    s.current=s.evaluate(i,length,rate);
                    s.target=s.evaluate(next,length,rate);
                    s.step=next>i?(s.target-s.current)/static_cast<float>(next-i):0.f;
                }
            }
            // Clamp interpolation roundoff to the declared endpoints.
            const float v=std::clamp(s.current,std::min(m.from,m.to),std::max(m.from,m.to));
            values.parameter(m.parameter)=v;
            s.current+=s.step;
        }
        return values;
    }
};
template<class F> Status mod_transform(Buffer& x,Effect e,const Hooks& h,F&& run) noexcept {
    ModRuntime mod(e,x.rate,x.count);
    return transform(x,h,[&](float v,std::size_t i){return run(v,i,mod.at(i,v),mod.tick);});
}
// STFT controls are evaluated on synthesis frames. For length-changing
// nodes the envelope uses normalized OUTPUT time; a follower scans input
// monotonically, independently of the selected freeze position.
struct FrameMod {
    Effect values;ModState states[max_parameters]{};
    unsigned rate;std::size_t inLength,outLength,previous=0;
    bool follower=false;
    FrameMod(Effect e,unsigned r,std::size_t n,std::size_t out) noexcept:values(e),rate(r),inLength(n),outLength(out){
        for(unsigned j=0;j<e.modulationCount;++j){
            states[j].lane=&e.modulation[j];
            if(states[j].lane->source==ModSource::Follower)follower=true;
        }
    }
    bool at(std::size_t center,const float* input,const Hooks& h) noexcept {
        center=std::min(center,outLength-1);
        float level=0;
        if(follower){
            const auto mapped=outLength>1?static_cast<std::size_t>((static_cast<uint64_t>(center)*(inLength-1))/(outLength-1)):0;
            const auto from=outLength>1?static_cast<std::size_t>((static_cast<uint64_t>(previous)*(inLength-1))/(outLength-1)):0;
            for(std::size_t i=from;i<=mapped;++i){
                if(checkpoint(h,i))return false;
                level+=std::min(1.f,std::abs(input[i]));
            }
            level/=static_cast<float>(mapped-from+1);
        }
        for(unsigned j=0;j<values.modulationCount;++j){
            auto& s=states[j];const auto& m=*s.lane;
            if(m.source==ModSource::Follower){
                const float dt=static_cast<float>(std::max<std::size_t>(1,center-previous))*1000.f/rate;
                const float coeff=std::exp(-dt/(level>s.env?m.attackMs:m.releaseMs));
                s.env=level+coeff*(s.env-level);
            }
            const float v=s.evaluate(center,outLength,rate);
            values.parameter(m.parameter)=v;
        }
        previous=center;return true;
    }
};
struct SpectralStats {unsigned size=0;std::size_t forward=0,inverse=0,wsolaFrames=0,wsolaComparisons=0,wsolaFilterTaps=0;};
struct EventStats {unsigned slices=0;std::size_t analysisSamples=0,joins=0;};
// Low-cost onset detector. Short, rate-aware frames combine amplitude and
// first difference; adaptive fast/slow baselines and hysteresis prevent a
// loud sustained sound from turning into dozens of slices. Scan twice so the
// relative floor is independent of take gain; never allocate a frame array.
Status event_map(const Buffer& x,Effect e,float* cuts,const Hooks& h,EventStats& stats) noexcept {
    const auto n=x.count,block=std::max<std::size_t>(1,samples_ms(5,x.rate));
    const auto minSlice=std::max<std::size_t>(1,samples_ms(e.b,x.rate));
    const auto pre=samples_ms(3,x.rate),snap=samples_ms(1,x.rate);
    cuts[0]=0;unsigned count=1;
    const auto feature=[&](std::size_t start,std::size_t end) noexcept {
        float amp=0,diff=0,peak=0,prev=start?std::clamp(x.data[start-1],-1.f,1.f):0.f;
        for(std::size_t k=start;k<end;++k){
            const float v=std::clamp(x.data[k],-1.f,1.f),a=std::abs(v);
            amp+=a;diff+=std::abs(v-prev);peak=std::max(peak,a);prev=v;
        }
        stats.analysisSamples+=end-start;
        return (amp+.35f*diff)/(end-start)+.08f*peak;
    };
    float peak=0;
    for(std::size_t i=0;i<n;i+=block){
        if(cancelled(h))return Status::Cancelled;
        peak=std::max(peak,feature(i,std::min(n,i+block)));
    }
    const float floor=1e-6f+peak*(.008f+.028f*(1-e.a)),ratio=1.3f+1.6f*(1-e.a);
    float fast=0,slow=0;bool armed=true;
    for(std::size_t i=0;i<n&&count<max_event_slices;i+=block){
        if(cancelled(h))return Status::Cancelled;
        const float level=feature(i,std::min(n,i+block)),old=fast;
        fast=.55f*level+.45f*fast;
        if(!armed&&(fast<=slow*1.12f+floor||level<=floor))armed=true;
        const bool onset=armed&&fast>slow*ratio+floor&&level>old*1.12f+floor;
        slow+=.10f*(level-slow);
        if(!onset)continue;
        // A rejected onset still disarms until the envelope subsides.
        armed=false;
        const auto last=static_cast<std::size_t>(cuts[count-1]);
        const auto nominal=i>pre?i-pre:0;
        if(nominal<last+minSlice||nominal>n||n-nominal<minSlice)continue;
        // Find a low-amplitude boundary within +/- 1 ms around the pre-roll,
        // never allowing a short slice. Prefer the nominal point on ties.
        const auto lo=std::max(last+minSlice,nominal>snap?nominal-snap:0);
        const auto hi=std::min(n-minSlice,nominal+snap);
        auto best=nominal;float score=std::abs(x.data[best])+std::abs(x.data[best-1]);
        for(auto k=lo;k<=hi;++k){
            const float v=std::abs(x.data[k])+std::abs(x.data[k-1]);
            if(v<score){score=v;best=k;}
        }
        stats.analysisSamples+=hi-lo+1;
        cuts[count++]=static_cast<float>(best);
    }
    cuts[count]=static_cast<float>(n);stats.slices=count;
    return Status::Ok;
}
Status event_render(Buffer& x,Buffer scratch,Effect e,const Hooks& h,std::size_t index,EventStats& stats) noexcept {
    const auto n=x.count;
    if(!n||!event_active(e))return Status::Ok;
    float* cuts=scratch.data,*extra=cuts+max_event_slices+1;
    auto rc=event_map(x,e,cuts,h,stats);if(rc!=Status::Ok)return rc;
    const auto count=stats.slices;
    if(h.eventMap)h.eventMap(h.user,index,cuts,count+1);
    if(cancelled(h))return Status::Cancelled;
    auto* a=x.data;
    const auto cut=[&](unsigned i) noexcept {return static_cast<std::size_t>(cuts[i]);};
    // Keep an exact duration, without dips on unedited joints. A short ramp
    // from the previous output sample declicks a changed seam. It occupies
    // at most half the new segment and leaves the pre-rolled onset intact.
    const auto fade=std::max<std::size_t>(1,samples_ms(2,x.rate));
    const auto join=[&](std::size_t at,std::size_t len) noexcept {
        if(!at||!len)return;
        const auto f=std::min(fade,len/2);
        if(!f)return;
        const float prev=a[at-1];
        for(std::size_t j=0;j<f;++j){const float t=static_cast<float>(j+1)/f;a[at+j]=wet_mix(prev,a[at+j],t);}
        ++stats.joins;
    };
    if(e.kind==Kind::EventShuffle){
        if(count<2)return Status::Ok;
        // Deterministic Fisher-Yates of indices, then concatenate full slices.
        float* order=extra,*src=order+max_event_slices;
        for(unsigned j=0;j<count;++j)order[j]=static_cast<float>(j);
        uint32_t seed=static_cast<uint32_t>(e.c);
        for(unsigned j=count-1;j>0;--j)std::swap(order[j],order[random_next(seed)%(j+1)]);
        bool changed=false;for(unsigned j=0;j<count;++j)changed|=static_cast<unsigned>(order[j])!=j;
        if(!changed)return Status::Ok;
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i))return Status::Cancelled;src[i]=a[i];}
        std::size_t at=0,previousEnd=0;
        for(unsigned j=0;j<count;++j){
            if(cancelled(h))return Status::Cancelled;
            const auto idx=static_cast<unsigned>(order[j]);const auto start=cut(idx),len=cut(idx+1)-start;
            for(std::size_t k=0;k<len;++k){if(checkpoint(h,k))return Status::Cancelled;a[at+k]=src[start+k];}
            if(j&&previousEnd!=start)join(at,len);
            at+=len;previousEnd=start+len;
        }
    }else if(e.kind==Kind::EventRepeat){
        const auto passes=static_cast<std::size_t>(e.c);
        // Backward expansion: every destination is >= its source. No full copy.
        for(unsigned j=count;j>0;--j){
            const auto start=cut(j-1),len=cut(j)-start;
            for(std::size_t p=passes;p>0;--p){
                const auto at=start*passes+(p-1)*len;
                for(std::size_t k=len;k>0;--k){if(checkpoint(h,k-1))return Status::Cancelled;a[at+k-1]=a[start+k-1];}
            }
        }
        x.count=n*passes;
        for(unsigned j=0;j<count;++j){
            if(cancelled(h))return Status::Cancelled;
            const auto start=cut(j),len=cut(j+1)-start;
            for(std::size_t p=1;p<passes;++p)join(start*passes+p*len,len);
        }
    }else if(e.kind==Kind::EventStutter){
        const auto passes=static_cast<std::size_t>(e.c);
        bool previousEdited=false;
        for(unsigned j=0;j<count;++j){
            if(cancelled(h))return Status::Cancelled;
            const auto start=cut(j),len=cut(j+1)-start,chunk=(len+passes-1)/passes;
            // Keep the first part of the current slice intact until copies finish.
            for(std::size_t k=chunk;k<len;k+=chunk){
                const auto size=std::min(chunk,len-k);
                for(std::size_t i=0;i<size;++i){if(checkpoint(h,i))return Status::Cancelled;a[start+k+i]=a[start+i];}
            }
            if(previousEdited)join(start,chunk);
            for(std::size_t k=chunk;k<len;k+=chunk)join(start+k,std::min(chunk,len-k));
            previousEdited=chunk<len;
        }
    }else if(e.kind==Kind::EventReverse){
        // Evaluate all mix lanes before any in-place reversal. A follower
        // therefore sees the original node input, not reversed or wet samples.
        if(e.modulationCount){
            FrameMod mod(e,x.rate,n,n);
            for(unsigned j=0;j<count;++j){
                if(!mod.at(cut(j),a,h))return Status::Cancelled;
                extra[j]=mod.values.c;
            }
        }
        float previousMix=0;
        for(unsigned j=0;j<count;++j){
            if(cancelled(h))return Status::Cancelled;
            const auto start=cut(j),len=cut(j+1)-start;
            const float mix=e.modulationCount?extra[j]:e.c;
            if(mix!=0)for(std::size_t k=0;k<len/2;++k){
                if(checkpoint(h,k))return Status::Cancelled;
                const float l=a[start+k],r=a[start+len-1-k];
                a[start+k]=wet_mix(l,r,mix);a[start+len-1-k]=wet_mix(r,l,mix);
            }
            if(mix!=0||previousMix!=0)join(start,len);
            previousMix=mix;
        }
    }
    return check_finite(x,h);
}
// WSOLA: search against the actual pending overlap, around absolute source
// time (rather than accumulating alignment offsets). Independent grain pitch
// uses interpolated reads; upward shifts get a one-time anti-alias FIR.
Status wsola_render(Buffer& x,Buffer scratch,Effect e,const Hooks& h,SpectralStats& stats) noexcept {
    const auto n=x.count;
    if(!n||!wsola_active(e))return Status::Ok;
    const auto out=spectral_length(e,x.rate,n);
    float* src=scratch.data;
    float highest=e.b;
    for(unsigned j=0;j<e.modulationCount;++j)if(e.modulation[j].parameter==1)
        highest=std::max(e.modulation[j].from,e.modulation[j].to);
    const float maxPitch=std::exp2(highest/12.f);
    // Fixed symmetric 25-tap windowed-sinc prefilter, no full extra buffer.
    // Conservative cutoff for the highest requested pitch (including lanes).
    constexpr int radius=12;
    if(maxPitch>1.001f){
        float taps[2*radius+1]{},sum=0;const float cut=.46f/maxPitch;
        for(int j=-radius;j<=radius;++j){
            const float win=.54f+.46f*std::cos(pi*j/radius);
            const float v=win*(j?std::sin(2*pi*cut*j)/(pi*j):2*cut);
            taps[j+radius]=v;sum+=v;
        }
        for(auto& v:taps)v/=sum;
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i))return Status::Cancelled;
            float v=0;
            if(i>=radius&&i+radius<n){
                const float* ptr=x.data+i-radius;
                for(int j=0;j<2*radius+1;++j)v+=ptr[j]*taps[j];
            }else{
                for(int j=-radius;j<=radius;++j){
                    const auto k=static_cast<int64_t>(i)+j;
                    if(k>=0&&static_cast<std::size_t>(k)<n)v+=x.data[k]*taps[j+radius];
                }
            }
            src[i]=v;
            stats.wsolaFilterTaps+=1+std::min<std::size_t>(i,radius)+std::min<std::size_t>(n-1-i,radius);
        }
    }else{
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i))return Status::Cancelled;src[i]=x.data[i];}
    }
    const auto at=[&](int k) noexcept {return k>=0&&static_cast<std::size_t>(k)<n?src[k]:0.f;};
    const auto sample=[&](int i,float f) noexcept {const float a=at(i);return f==0?a:wet_mix(a,at(i+1),f);};
    const auto read=[&](int sourceCenter,float offset) noexcept {
        const int whole=static_cast<int>(std::floor(offset));
        return sample(sourceCenter+whole,offset-whole);
    };
    const auto hop=wsola_hop(e,x.rate,n);
    const int search=static_cast<int>(std::min(hop/2,samples_ms(12,x.rate)));
    const int coarse=static_cast<int>(wsola_stride(x.rate));
    const std::size_t stride=static_cast<std::size_t>(coarse),points=wsola_points(e,x.rate,n);
    float* indices=src+n,*fractions=indices+points,*reference=fractions+points;
    FrameMod mod(e,x.rate,n,out);
    // First frame starts at output -hop; later frames cover the pending
    // previous half plus a new full-amplitude half. Complementary crossfade.
    for(std::size_t center=0;;center+=hop){
        if(cancelled(h))return Status::Cancelled;
        if(e.modulationCount&&!mod.at(center,src,h))return Status::Cancelled;
        const auto& p=e.modulationCount?mod.values:e;
        const float pitch=std::exp2(p.b/12.f);
        const int nominal=static_cast<int>(std::min<double>(n-1,std::round(center/static_cast<double>(e.a))));
        int selected=nominal;
        const auto base=center>=hop?center-hop:0;
        const auto overlap=center?std::min(hop,out-base):0;
        if(overlap&&search){
            float energy=0;std::size_t sampled=0;
            // Relative positions and interpolation weights are identical for
            // every candidate. Compute them once per frame, not per comparison.
            for(std::size_t j=0;j<overlap;j+=stride){
                const float offset=(static_cast<float>(j)-hop)*pitch;
                indices[sampled]=std::floor(offset);fractions[sampled]=offset-indices[sampled];
                const float v=x.data[base+j];reference[sampled++]=v;energy+=v*v;
            }
            if(energy>1e-10f){
                float best=-2.f;int bestOffset=0;
                const auto score=[&](int off){
                    if(cancelled(h))return false;
                    const int candidate=nominal+off;
                    if(candidate<0||static_cast<std::size_t>(candidate)>=n)return true;
                    float dot=0,other=0;
                    for(std::size_t j=0;j<sampled;++j){
                        const float v=sample(candidate+static_cast<int>(indices[j]),fractions[j]);
                        dot+=reference[j]*v;other+=v*v;
                    }
                    stats.wsolaComparisons+=sampled;
                    // Gentle preference for nearby alignments; avoid jumping
                    // arbitrarily amongst equal scores or silent windows.
                    const float value=other>1e-10f?dot/std::sqrt(energy*other)-.015f*std::abs(off)/search:-2.f;
                    if(value>best){best=value;bestOffset=off;}
                    return true;
                };
                if(!score(0))return Status::Cancelled;
                for(int off=-search;off<=search;off+=coarse)if(off&&!score(off))return Status::Cancelled;
                const int coarseBest=bestOffset;
                for(int off=std::max(-search,coarseBest-coarse+1);off<=std::min(search,coarseBest+coarse-1);++off)
                    if(off!=coarseBest&&!score(off))return Status::Cancelled;
                selected+=bestOffset;
            }
        }
        for(std::size_t j=0;j<overlap;++j){
            if(checkpoint(h,j))return Status::Cancelled;
            const float t=static_cast<float>(j)/hop;
            x.data[base+j]=wet_mix(x.data[base+j],read(selected,(static_cast<float>(j)-hop)*pitch),t);
        }
        if(center<out)for(std::size_t j=0;j<std::min(hop,out-center);++j){
            if(checkpoint(h,j))return Status::Cancelled;
            x.data[center+j]=read(selected,j*pitch);
        }
        ++stats.wsolaFrames;
        // The last frame completes the pending crossfade, including a partial hop.
        if(center>=out)break;
    }
    x.count=out;
    return check_finite(x,h);
}
Status spectral_render(Buffer& x,Buffer scratch,Effect e,const Hooks& h,SpectralStats& stats) noexcept {
    const auto input=x.count;
    if(!input||!spectral(e))return Status::Ok;
    const auto out=spectral_length(e,x.rate,input);
    const unsigned n=fft_size(e,x.rate),half=n/2,bins=half+1;
    const bool phase=e.kind==Kind::PhaseVocoder;
    const unsigned hop=phase?n/4:half;
    stats.size=n;
    const bool copy=spectral_copy(e),random=e.kind==Kind::PaulStretch||e.kind==Kind::SpectralFreeze;
    const bool smear=e.kind==Kind::SpectralSmear,formant=e.kind==Kind::FormantShift;
    float* src=copy?scratch.data:x.data;
    float* z=scratch.data+(copy?input:0);
    float* roots=z+2*n,*window=roots+n,*mag=window+n;
    float* aux=smear||formant?mag+bins:nullptr;
    float* prefix=formant?aux+bins:nullptr;
    float* prevPhase=phase?mag+bins:nullptr,*synthPhase=phase?prevPhase+bins:nullptr,*prevMag=phase?synthPhase+bins:nullptr;
    fft::Plan fft{n,roots};
    auto rc=fft.prepare(h);if(rc!=Status::Ok)return rc;
    for(unsigned j=0;j<n;++j){
        if(checkpoint(h,j))return Status::Cancelled;
        window[j]=std::sin(pi*j/n); // periodic sqrt Hann, 50% overlap
    }
    if(copy)for(std::size_t i=0;i<input;++i){
        if(checkpoint(h,i))return Status::Cancelled;
        src[i]=x.data[i];
    }
    if(smear)std::fill_n(aux,bins,0.f);
    const auto analyze=[&](int64_t center) noexcept {
        for(unsigned j=0;j<n;++j){
            const auto idx=center+j-half;
            z[2*j]=idx>=0&&static_cast<std::size_t>(idx)<input?src[idx]*window[j]:0.f;
            z[2*j+1]=0;
        }
        auto rc=fft.transform(z,false,h);if(rc!=Status::Ok)return rc;
        ++stats.forward;
        for(unsigned k=0;k<bins;++k){
            const float re=z[2*k],im=z[2*k+1];
            mag[k]=std::sqrt(re*re+im*im);
            if(!std::isfinite(mag[k]))return Status::NonFinite;
        }
        return Status::Ok;
    };
    int64_t cached=-1;
    if(!copy){
        cached=static_cast<int64_t>(std::round(e.a*(input-1)));
        rc=analyze(cached);if(rc!=Status::Ok)return rc;
    }
    for(std::size_t i=0;i<out;++i){
        if(checkpoint(h,i))return Status::Cancelled;
        x.data[i]=0;
    }
    FrameMod mod(e,x.rate,input,out);
    uint32_t seed=0x5beaf123u;
    // Centered analysis frames ensure all output samples are covered,
    // including the last partial hop. No extra output-sized weight buffer:
    // two Hann windows sum to unity; phase vocoder uses four, scaled by .5.
    const int64_t last=static_cast<int64_t>(((out-1+hop-1)/hop)*hop)+(phase?hop:0);
    int64_t prevAnalysis=0;bool firstPhase=true;
    for(int64_t center=phase?-static_cast<int64_t>(hop):0;center<=last;center+=hop){
        if(cancelled(h))return Status::Cancelled;
        if(e.modulationCount&&!mod.at(static_cast<std::size_t>(std::max<int64_t>(0,center)),src,h))return Status::Cancelled;
        const auto& p=e.modulationCount?mod.values:e;
        const int64_t analysis=e.kind==Kind::PaulStretch||phase?static_cast<int64_t>(std::round(center/e.a)):
            e.kind==Kind::SpectralFreeze?static_cast<int64_t>(std::round(p.a*(input-1))):center;
        // Random-phase modes reuse magnitudes whenever the source center
        // is unchanged. For smear/formant the original complex frame is needed.
        if(!random||analysis!=cached){
            rc=analyze(analysis);if(rc!=Status::Ok)return rc;cached=analysis;
        }
        if(formant&&p.a!=0&&p.c!=0){
            // O(N) moving magnitude envelope via prefix sums. Warp the smooth
            // envelope only, leaving fine spectral harmonic locations intact.
            prefix[0]=0;
            for(unsigned k=0;k<bins;++k)prefix[k+1]=prefix[k]+mag[k];
            const unsigned radius=std::max(2u,static_cast<unsigned>(180.f*n/x.rate+.5f));
            for(unsigned k=0;k<bins;++k){
                const auto lo=k>radius?k-radius:0,hi=std::min(bins-1,k+radius);
                aux[k]=(prefix[hi+1]-prefix[lo])/(hi-lo+1);
            }
        }
        bool reset=firstPhase;
        if(phase&&!firstPhase&&p.c>0){
            float flux=0,total=0;
            for(unsigned k=0;k<bins;++k){flux+=std::max(0.f,mag[k]-prevMag[k]);total+=mag[k];}
            reset=flux>total*(1.05f-.85f*p.c);
        }
        const float analysisHop=phase?static_cast<float>(std::max<int64_t>(1,analysis-prevAnalysis)):1.f;
        const float decay=smear?std::exp(-1000.f*hop/(p.a*x.rate)):0.f;
        const float warp=formant?std::exp2(-p.a/12.f):1.f;
        for(unsigned k=0;k<bins;++k){
            float re=z[2*k],im=z[2*k+1],m=mag[k];
            if(random){
                if(e.kind==Kind::PaulStretch){
                    const float smooth=(mag[k?k-1:k]+m+mag[std::min(k+1,bins-1)])/3;
                    m=wet_mix(m,smooth,p.c);
                }
                fft.unit(random_next(seed),re,im);re*=m;im*=m;
            }else if(phase){
                const float angle=std::atan2(im,re);
                if(reset)synthPhase[k]=angle;
                else{
                    const auto wrap=[](float v) noexcept {return v-2*pi*std::floor(v/(2*pi)+.5f);};
                    const float omega=2*pi*k/n;
                    const float delta=wrap(angle-prevPhase[k]-omega*analysisHop);
                    synthPhase[k]=wrap(synthPhase[k]+(omega+delta/analysisHop)*hop);
                }
                prevPhase[k]=angle;prevMag[k]=m;
                // Phase lookup uses the shared FFT's roots; no per-bin sincos.
                const int q=static_cast<int>(std::round(-synthPhase[k]*n/(2*pi)));
                fft.unit(static_cast<unsigned>(q),re,im);re*=m;im*=m;
            }else if(smear){
                aux[k]=std::max(m,aux[k]*decay);
                const float desired=wet_mix(m,aux[k],p.c);
                if(m>1e-12f){const float gain=desired/m;re*=gain;im*=gain;}
                else if(desired>0){fft.unit(random_next(seed),re,im);re*=desired;im*=desired;}
            }else if(formant&&p.a!=0&&p.c!=0){
                const float at=k*warp;
                // Out-of-band envelope is attenuated rather than clamped
                // to the Nyquist endpoint.
                const float target=at<=bins-1?interpolate(aux,bins,at):0.f;
                const float gain=std::clamp(target/std::max(aux[k],1e-8f),.125f,8.f);
                const float g=wet_mix(1.f,gain,p.c);re*=g;im*=g;
            }
            if(k==0||k==half){
                // DC/Nyquist bins of a real signal must be real. Preserve
                // full magnitude under randomization by using a random sign.
                if(random||phase)re=std::copysign(m,re);
                im=0;
            }
            z[2*k]=re;z[2*k+1]=im;
            if(k&&k<half){z[2*(n-k)]=re;z[2*(n-k)+1]=-im;}
        }
        if(phase){prevAnalysis=analysis;firstPhase=false;}
        rc=fft.transform(z,true,h);if(rc!=Status::Ok)return rc;
        ++stats.inverse;
        for(unsigned j=0;j<n;++j){
            const auto idx=center+j-half;
            if(idx>=0&&static_cast<std::size_t>(idx)<out)x.data[idx]+=z[2*j]*window[j]*(phase?.5f:1.f);
        }
    }
    x.count=out;
    if(random){
        const auto fade=std::min(out/2,samples_ms(5,x.rate));
        rc=edge_fades(x.data,out,fade,true,true,h);if(rc!=Status::Ok)return rc;
    }
    return check_finite(x,h);
}
// A classic channel vocoder: logarithmic analysis and synthesis bands,
// shared RBJ bandpass coefficients, block-rate peak envelopes, linear gain ramps.
// No FFT or clip-sized scratch; trig and filter setup outside the sample hot path.
struct VoiceBand {
    float cosine=0,sine=0,b=0,a1=0,a2=0,az1=0,az2=0,sz1=0,sz2=0;
    float peak=0,env=0,gain=0,delta=0;
    float run(float v,float& z1,float& z2) const noexcept {
        const float feed=b*v,y=feed+z1;
        z1=z2-a1*y;z2=-feed-a2*y;return y;
    }
    void configure(float q) noexcept {
        const float alpha=sine/(2*q),inv=1/(1+alpha);
        b=alpha*inv;a1=-2*cosine*inv;a2=(1-alpha)*inv;
    }
};
float poly_blep(float phase,float step) noexcept {
    if(phase<step){const float t=phase/step;return t+t-t*t-1;}
    if(phase>1-step){const float t=(phase-1)/step;return t*t+t+t+1;}
    return 0;
}
float carrier_wave(unsigned shape,float& phase,float step) noexcept {
    const float p=phase;phase+=step;if(phase>=1)phase-=1;
    if(shape==0)return 2*p-1-poly_blep(p,step);
    const float duty=shape==1?.5f:.25f;
    const float shifted=p>=duty?p-duty:p+1-duty;
    return (p<duty?1.f:-1.f)-(2*duty-1)+poly_blep(p,step)-poly_blep(shifted,step);
}
Status vocoder(Buffer& x,Effect e,const Hooks& h) noexcept {
    const auto n=static_cast<unsigned>(e.a),rate=x.rate,shape=static_cast<unsigned>(e.c);
    constexpr unsigned maxBands=24;
    VoiceBand bands[maxBands]{};
    const float low=100,high=std::min(8000.f,rate*.4f),logRange=std::log(high/low);
    const float spacing=logRange/(n-1),qBase=1.f/(2*std::sinh(spacing*.5f));
    for(unsigned j=0;j<n;++j){
        const float w=2*pi*low*std::exp(spacing*j)/rate;
        bands[j].cosine=std::cos(w);bands[j].sine=std::sin(w);
    }
    const unsigned block=std::max(1u,rate/1000u);
    const float invBlock=1.f/block,ratioToBand=std::log(2.f)/(12*spacing);
    float attack=0,release=0,lastAttack=-1,lastRelease=-1,lastWidth=-1;
    const float invRate=1.f/rate;
    float phase=0,phase2=.25f,step=e.b*invRate,lastSpread=-1,detune=1;
    unsigned untilTick=0;
    float hpState=0,noiseState=0;
    const float hp=1-std::exp(-2*pi*std::min(2500.f,rate*.3f)/rate);
    const float mix=e.wetMix*.01f;
    uint32_t rng=0x9e3779b9u;
    ModRuntime mod(e,rate,x.count);
    return transform(x,h,[&](float v,std::size_t i){
        const Effect& p=e.modulationCount?mod.at(i,v):e;
        if(!untilTick){
            untilTick=block;
            if(p.parameter(4)!=lastAttack){lastAttack=p.parameter(4);attack=1-std::exp(-1000.f*block/(lastAttack*rate));}
            if(p.parameter(5)!=lastRelease){lastRelease=p.parameter(5);release=1-std::exp(-1000.f*block/(lastRelease*rate));}
            if(p.parameter(7)!=lastWidth){
                lastWidth=p.parameter(7);
                for(unsigned j=0;j<n;++j)bands[j].configure(std::clamp(qBase/lastWidth,.3f,24.f));
            }
            if(p.parameter(3)!=lastSpread){lastSpread=p.parameter(3);detune=std::exp2(lastSpread/1200.f);}
            // Freeze captures the first 60 ms if enabled from the start.
            const float tracking=i<rate*60/1000?1.f:1-p.parameter(9);
            for(unsigned j=0;j<n;++j){
                auto& b=bands[j];b.env+=(b.peak-b.env)*(b.peak>b.env?attack:release)*tracking;b.peak=0;
            }
            for(unsigned j=0;j<n;++j){
                const float source=wet_mix(static_cast<float>(j),static_cast<float>(n-1-j),p.parameter(10))-p.parameter(6)*ratioToBand;
                float target=0;
                if(source>=0&&source<=n-1){
                    const auto k=static_cast<unsigned>(source);
                    target=wet_mix(bands[k].env,bands[std::min(k+1,n-1)].env,source-k);
                }
                bands[j].delta=(target-bands[j].gain)*invBlock;
            }
        }
        // Oscillator phase is continuous across modulation updates.
        --untilTick;
        step=p.b*invRate;const float step2=step*detune;
        const float noise=static_cast<float>(random_next(rng)>>8)*(2.f/16777216.f)-1.f;
        float carrier=shape==3?noise:carrier_wave(shape,phase,step);
        if(shape!=3&&lastSpread>0)carrier=.5f*(carrier+carrier_wave(shape,phase2,step2));
        hpState+=hp*(v-hpState);noiseState+=hp*(noise-noiseState);
        float out=0;
        for(unsigned j=0;j<n;++j){
            auto& b=bands[j];b.peak=std::max(b.peak,std::abs(b.run(v,b.az1,b.az2)));
            b.gain=std::max(0.f,b.gain+b.delta);
            out+=b.run(carrier,b.sz1,b.sz2)*b.gain;
        }
        // High-passed speech excites the noise carrier for fricatives.
        out=out*1.5f+p.parameter(8)*std::abs(v-hpState)*(noise-noiseState);
        return wet_mix(v,out,mix);
    });
}
Status apply_modulated(Buffer& x,Effect e,const Hooks& h) noexcept {
    const auto rate=x.rate;
    switch(e.kind){
    case Kind::Gain:return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){return v*p.a;});
    case Kind::Bias:return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){return v+p.a;});
    case Kind::Ring:case Kind::Tremolo: {
        Oscillator osc(e.a,rate);float hz=e.a;const bool ring=e.kind==Kind::Ring;
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool tick){
            if(tick&&p.a!=hz){hz=p.a;osc.set(hz,rate);}
            return ring_sample(v,osc.next(),p.b,ring);
        });
    }
    case Kind::Echo:
        return mod_transform(x,e,h,[&](float v,std::size_t i,const Effect& p,bool){
            const auto delay=std::max<std::size_t>(1,samples_ms(p.a,rate));
            return i>=delay?v+p.b*x.data[i-delay]:v;
        });
    case Kind::Lowpass:case Kind::Highpass:case Kind::DCBlock: {
        float pole=0,z=0;const bool low=e.kind==Kind::Lowpass;
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool tick){
            if(tick)pole=std::exp(-2*pi*p.a/rate);
            z+=(1-pole)*(v-z);return low?z:v-z;
        });
    }
    case Kind::Allpass:{
        float in=0,out=0;
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool){
            const float y=p.a*v+in-p.a*out;in=v;out=y;return wet_mix(v,y,p.b);
        });
    }
    case Kind::PeakEq:case Kind::Bandpass:case Kind::Notch:case Kind::LowShelf:case Kind::HighShelf: {
        Biquad filter{};
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool tick){
            if(tick){auto f=make_biquad(p,rate);f.z1=filter.z1;f.z2=filter.z2;filter=f;}
            return filter.run(v);
        });
    }
    case Kind::WaveShape:
        return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){
            return shape_sample(v,p.a,p.b);
        });
    case Kind::HardClip:
        return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){return wet_mix(v,std::clamp(v*p.a,-1.f,1.f),p.b);});
    case Kind::Bitcrusher: {
        const int levels=(1<<(static_cast<int>(e.a)-1))-1;const float step=levels?1.f/levels:0;
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool){
            return crush_sample(v,levels,step,p.b,p.c);
        });
    }
    case Kind::RateReduce: {
        float phase=0,held=0;
        return mod_transform(x,e,h,[&](float v,std::size_t i,const Effect& p,bool){
            if(i==0)held=v;else{phase+=std::min(p.a/rate,1.f);if(phase>=1){phase-=1;held=v;}}
            return wet_mix(v,held,p.b);
        });
    }
    case Kind::Wavefolder:
        return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){
            return fold_sample(v,p.a,p.b,p.c);
        });
    case Kind::Rectifier:
        return mod_transform(x,e,h,[](float v,std::size_t,const Effect& p,bool){
            return rect_sample(v,p.a,p.b);
        });
    case Kind::Slew: {
        float z=0,maxstep=0;
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool tick){
            if(tick)maxstep=1000.f/(p.a*rate);
            z+=std::clamp(v-z,-maxstep,maxstep);return wet_mix(v,z,p.b);
        });
    }
    case Kind::Phaser: {
        Oscillator osc(e.a,rate);float hz=e.a,z[4]={};
        return mod_transform(x,e,h,[&](float v,std::size_t,const Effect& p,bool tick){
            if(tick&&p.a!=hz){hz=p.a;osc.set(hz,rate);}
            const float g=.2f+.7f*p.b*osc.next();float y=v;
            for(auto& state:z){const float out=-g*y+state;state=y+g*out;y=out;}
            return wet_mix(v,y,p.c);
        });
    }
    default:return Status::Invalid;
    }
}
// Fold static parallel mix into the node's existing linear dry/wet blend.
// Internal state sees exactly the original dry signal; no dry snapshot needed.
// Automation and other length/phase-domain algorithms take the generic route.
Effect fold_mix(Effect e) noexcept {
    if(e.wetMix<=0||e.wetMix>=100||e.modulationCount)return e;
    const float mix=e.wetMix*.01f;
    switch(e.kind){
    case Kind::Gain:e.a=(1.f-mix)+mix*e.a;break;
    case Kind::Bias:e.a*=mix;break;
    case Kind::Ring:case Kind::Tremolo:case Kind::Allpass:case Kind::WaveShape:
    case Kind::HardClip:case Kind::RateReduce:case Kind::Rectifier:case Kind::Slew:
        e.b*=mix;break;
    case Kind::Bitcrusher:case Kind::Wavefolder:case Kind::Chebyshev:
    case Kind::Chorus:case Kind::Vibrato:case Kind::Phaser:case Kind::Comb:
    case Kind::Diffusion:case Kind::Reverb:case Kind::PitchShift:
        e.c*=mix;break;
    default:return e;
    }
    e.wetMix=100;return e;
}
bool has_tail(Effect e) noexcept {
    return (e.kind==Kind::Echo&&active_parameter(e,1,e.b))||(e.kind==Kind::Comb&&e.c!=0)||
           (e.kind==Kind::Diffusion&&e.c!=0)||(e.kind==Kind::Reverb&&e.c!=0)||(e.kind==Kind::SpectralSmear&&active_parameter(e,2,e.c));
}
bool already_finite(Kind k) noexcept {
    // All map-based nodes check their output in-line. Permutations/copies,
    // bounded fades and multiply-by-decay cannot introduce non-finite values.
    switch(k){
    case Kind::Gain:case Kind::Ring:case Kind::Echo:case Kind::Rate:
    case Kind::Lowpass:case Kind::Highpass:case Kind::Allpass:case Kind::PeakEq:
    case Kind::WaveShape:case Kind::Normalize:case Kind::Reverse:case Kind::Crop:
    case Kind::Repeat:case Kind::PingPong:case Kind::Stutter:case Kind::Slice:case Kind::Shuffle:
    case Kind::HardClip:case Kind::Bitcrusher:case Kind::RateReduce:case Kind::Wavefolder:
    case Kind::Rectifier:case Kind::Slew:case Kind::Chebyshev:case Kind::Bias:
    case Kind::Bandpass:case Kind::Notch:case Kind::LowShelf:case Kind::HighShelf:case Kind::DCBlock:
    case Kind::Tremolo:case Kind::Chorus:case Kind::Vibrato:case Kind::Flanger:case Kind::Phaser:
    case Kind::Comb:case Kind::Diffusion:case Kind::Reverb:case Kind::Gate:case Kind::Compressor:
    case Kind::Limiter:case Kind::Transient:case Kind::Fade:
    case Kind::TimeStretch:case Kind::PitchShift:case Kind::GrainCloud:case Kind::GrainFreeze:
    case Kind::PaulStretch:case Kind::SpectralFreeze:case Kind::SpectralSmear:case Kind::FormantShift:case Kind::PhaseVocoder:case Kind::Wsola:case Kind::EventShuffle:case Kind::EventRepeat:case Kind::EventStutter:case Kind::EventReverse:case Kind::Vocoder:return true;
    }
    return false;
}
Status apply(Buffer& x,Buffer s,Effect e,const Hooks& h) noexcept {
    if(e.kind==Kind::Vocoder)return vocoder(x,e,h);
    if(e.modulationCount)return apply_modulated(x,e,h);
    auto* a=x.data; const auto rate=x.rate; const std::size_t n=x.count;
    switch(e.kind) {
    case Kind::Gain:
        if(e.a==1)break;
        return transform(x,h,[&](float v,std::size_t){return v*e.a;});
    case Kind::Reverse:
        for(std::size_t i=0;i<n/2;++i){if(checkpoint(h,i)) return Status::Cancelled; std::swap(a[i],a[n-1-i]);} break;
    case Kind::Ring:
    case Kind::Tremolo: {
        if(e.b==0)break;
        Oscillator osc(e.a,rate);
        const bool ring=e.kind==Kind::Ring;
        return transform(x,h,[&](float v,std::size_t){
            return ring_sample(v,osc.next(),e.b,ring);
        });
    }
    case Kind::Echo: {
        if(e.b==0)break;
        const auto delay=std::max<std::size_t>(1,samples_ms(e.a,rate));
        for(std::size_t i=delay;i<n;++i){
            if(checkpoint(h,i))return Status::Cancelled;
            const auto v=a[i]+e.b*a[i-delay];if(!std::isfinite(v))return Status::NonFinite;a[i]=v;
        } break;
    }
    case Kind::Rate: {
        if(!n || e.a==1) break;
        // A contraction reads forward, an expansion backwards. Neither can
        // overwrite a source sample before it is read; no full-input scratch.
        x.count=static_cast<std::size_t>(std::ceil(static_cast<double>(n)/e.a));
        for(std::size_t j=0;j<x.count;++j){
            if(checkpoint(h,j))return Status::Cancelled;
            const auto i=e.a<1?x.count-1-j:j;
            const float v=interpolate(a,n,static_cast<float>(i)*e.a);
            if(!std::isfinite(v))return Status::NonFinite;
            a[i]=v;
        } break;
    }
    case Kind::Crop: {
        const auto first=crop_first(n,e.a),last=crop_last(n,e.b);
        x.count=last-first;
        for(std::size_t i=0;i<x.count;++i){if(checkpoint(h,i)) return Status::Cancelled; a[i]=a[first+i];} break;
    }
    case Kind::Lowpass:
    case Kind::Highpass:
    case Kind::DCBlock: {
        const float pole=std::exp(-2*pi*e.a/rate);float z=0;
        const bool low=e.kind==Kind::Lowpass;
        return transform(x,h,[&](float in,std::size_t){z+=(1-pole)*(in-z);return low?z:in-z;});
    }
    case Kind::Allpass: {
        if(e.b==0)break;
        float previousIn=0,previousOut=0;
        return transform(x,h,[&](float in,std::size_t){
            const float out=e.a*in+previousIn-e.a*previousOut;
            previousIn=in;previousOut=out;return wet_mix(in,out,e.b);
        });
    }
    case Kind::PeakEq:case Kind::Bandpass:case Kind::Notch:case Kind::LowShelf:case Kind::HighShelf: {
        if((e.kind==Kind::PeakEq||e.kind==Kind::LowShelf||e.kind==Kind::HighShelf)&&e.b==0)break;
        auto filter=make_biquad(e,rate);
        return transform(x,h,[&](float in,std::size_t){return filter.run(in);});
    }
    case Kind::WaveShape: {
        if(e.b==0)break;
        return transform(x,h,[&](float in,std::size_t){
            return shape_sample(in,e.a,e.b);
        });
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
        float peak=0;for(std::size_t i=0;i<n;++i){if(checkpoint(h,i))return Status::Cancelled;peak=std::max(peak,std::abs(a[i]));}
        if(peak>0){const float g=std::min(4.f,e.a/peak);return transform(x,h,[&](float v,std::size_t){return v*g;});}
        break;
    }
    case Kind::HardClip:
        if(e.b==0)break;
        return transform(x,h,[&](float v,std::size_t){return wet_mix(v,std::clamp(v*e.a,-1.f,1.f),e.b);});
    case Kind::Bitcrusher: {
        if(e.c==0)break;
        const int bits=static_cast<int>(e.a),levels=(1<<(bits-1))-1;
        const float step=levels?1.f/levels:0;
        return transform(x,h,[&](float v,std::size_t){
            return crush_sample(v,levels,step,e.b,e.c);
        });
    }
    case Kind::RateReduce: {
        if(e.b==0||e.a>=rate)break;
        const float step=e.a/rate;float phase=0,held=0;
        return transform(x,h,[&](float v,std::size_t i){
            if(i==0){held=v;}else{phase+=step;if(phase>=1){phase-=1;held=v;}}
            return wet_mix(v,held,e.b);
        });
    }
    case Kind::Wavefolder:
        if(e.c==0)break;
        return transform(x,h,[&](float v,std::size_t){
            return fold_sample(v,e.a,e.b,e.c);
        });
    case Kind::Rectifier:
        if(e.b==0)break;
        return transform(x,h,[&](float v,std::size_t){return rect_sample(v,e.a,e.b);});
    case Kind::Slew: {
        if(e.b==0)break;
        float z=0;const float maxstep=1000.f/(e.a*rate);
        return transform(x,h,[&](float v,std::size_t){z+=std::clamp(v-z,-maxstep,maxstep);return wet_mix(v,z,e.b);});
    }
    case Kind::Chebyshev: {
        if(e.c==0)break;
        const int order=static_cast<int>(e.a);
        return transform(x,h,[&](float v,std::size_t){
            const float f=std::clamp(v*e.b,-1.f,1.f);
            const float f2=f*f;
            float shaped=0;
            switch(order){
            case 2: shaped=f2;break; // (T2+1)/2
            case 3: shaped=f*(4*f2-3);break;
            case 4: shaped=4*f2*(f2-1);break; // (T4-1)/2
            default: shaped=f*(16*f2*f2-20*f2+5);break;
            }
            return wet_mix(v,shaped,e.c);
        });
    }
    case Kind::Bias:
        if(e.a==0)break;
        return transform(x,h,[&](float v,std::size_t){return v+e.a;});
    case Kind::Chorus:case Kind::Vibrato:case Kind::Flanger: {
        const auto count=local_workspace(e,rate);
        if(!count||!n)break;
        for(std::size_t i=0;i<count;++i){if(checkpoint(h,i))return Status::Cancelled;s.data[i]=0;}
        DelayLine line{s.data,count,0};Oscillator osc(e.a,rate);
        const float base=mod_base(e)*rate/1000.f,depth=e.b*rate/1000.f;
        const float feedback=e.kind==Kind::Flanger?e.c:0.f,mix=e.kind==Kind::Flanger?.5f:e.c;
        return transform(x,h,[&](float v,std::size_t){
            const float delay=std::clamp(base+depth*osc.next(),1.f,static_cast<float>(count-2));
            const float wet=line.read(delay);line.push(v+feedback*wet);return wet_mix(v,wet,mix);
        });
    }
    case Kind::Phaser: {
        if(e.c==0)break;
        Oscillator osc(e.a,rate);float z[4]={};
        return transform(x,h,[&](float v,std::size_t){
            const float g=.2f+.7f*e.b*osc.next();
            float y=v;
            for(auto& state:z){const float out=-g*y+state;state=y+g*out;y=out;}
            return wet_mix(v,y,e.c);
        });
    }
    case Kind::Comb:case Kind::Diffusion:case Kind::Reverb: {
        const auto count=local_workspace(e,rate);
        if(!count||!n)break;
        for(std::size_t i=0;i<count;++i){if(checkpoint(h,i))return Status::Cancelled;s.data[i]=0;}
        if(e.kind!=Kind::Reverb){
            DelayLine line{s.data,count,0};
            const bool comb=e.kind==Kind::Comb;
            return transform(x,h,[&](float v,std::size_t){
                const float wet=comb?line.comb(v,e.b):line.allpass(v,e.b);
                return wet_mix(v,wet,e.c);
            });
        }
        DelayLine lines[6]{};float feedback[4]{},damp[4]{};
        std::size_t offset=0;
        for(unsigned j=0;j<6;++j){
            const auto len=std::max<std::size_t>(1,samples_ms(reverb_delays[j]*e.a,rate));
            lines[j]={s.data+offset,len,0};offset+=len;
            if(j<4)feedback[j]=std::pow(.001f,static_cast<float>(len)/(rate*e.b));
        }
        return transform(x,h,[&](float v,std::size_t){
            float wet=0;
            for(unsigned j=0;j<4;++j){
                const float old=lines[j].delayed();damp[j]+=.65f*(old-damp[j]);
                lines[j].push(v+feedback[j]*damp[j]);wet+=old;
            }
            wet*=.25f;
            wet=lines[4].allpass(wet,.65f);wet=lines[5].allpass(wet,.65f);
            return wet_mix(v,wet,e.c);
        });
    }
    case Kind::Gate: {
        const float threshold=db_amp(e.a),open=smooth_coeff(e.b,rate),close=smooth_coeff(e.c,rate);
        const float detector=smooth_coeff(1.f,rate);
        float env=0,gain=0;
        return transform(x,h,[&](float v,std::size_t){
            env=std::max(std::abs(v),env*detector);
            const float target=env>=threshold?1.f:0.f,c=target>gain?open:close;
            gain=target+c*(gain-target);return v*gain;
        });
    }
    case Kind::Compressor:case Kind::Limiter: {
        if(e.kind==Kind::Compressor&&e.b==1)break;
        const bool limit=e.kind==Kind::Limiter;
        const float makeup=limit?db_amp(e.c):1.f;
        const float threshold=db_amp(e.a),release=smooth_coeff(limit?e.b:e.c,rate),
                    attack=smooth_coeff(5.f,rate),exponent=limit?1.f:1.f-1.f/e.b;
        float env=0,gain=1,target=1;unsigned control=0;
        const unsigned interval=std::max(1u,rate/1000u);
        return transform(x,h,[&](float v,std::size_t){
            const float mag=std::abs(v);
            if(limit){
                target=mag>threshold?threshold/mag:1.f;
                gain=target<gain?target:target+release*(gain-target);
                return std::clamp(v*gain,-threshold,threshold)*makeup;
            }
            const float c=mag>env?attack:release;env=mag+c*(env-mag);
            // Expensive power function only at a 1 kHz-ish control cadence.
            if(control==0){target=env>threshold?std::pow(threshold/env,exponent):1.f;}
            if(++control>=interval)control=0;
            const float gc=target<gain?attack:release;gain=target+gc*(gain-target);
            return v*gain;
        });
    }
    case Kind::Transient: {
        if(e.a==0)break;
        float fast=0,slow=0;const float f=smooth_coeff(e.b,rate),s2=smooth_coeff(e.c,rate);
        return transform(x,h,[&](float v,std::size_t){
            const float mag=std::abs(v);fast=mag+f*(fast-mag);slow=mag+s2*(slow-mag);
            const float difference=std::clamp((fast-slow)/(fast+slow+1e-6f),-1.f,1.f);
            return v*(1+e.a*difference);
        });
    }
    case Kind::Vocoder:case Kind::PaulStretch:case Kind::SpectralFreeze:case Kind::SpectralSmear:case Kind::FormantShift:case Kind::PhaseVocoder:case Kind::Wsola:case Kind::EventShuffle:case Kind::EventRepeat:case Kind::EventStutter:case Kind::EventReverse:return Status::Invalid;
    case Kind::TimeStretch:case Kind::PitchShift:case Kind::GrainCloud:case Kind::GrainFreeze:
        return grain_render(x,s,e,h);
    case Kind::Fade: {
        auto rc=edge_fades(a,n,samples_ms(e.a,rate),true,false,h);
        if(rc!=Status::Ok)return rc;
        return edge_fades(a,n,samples_ms(e.b,rate),false,true,h);
    }
    }
    return Status::Ok;
}
}
bool supported_rate(unsigned r) noexcept {return r==48000 || r==32000 || r==24000 || r==16000 || r==12000 || r==8000;}
const Descriptor* descriptors(std::size_t& count) noexcept {count=sizeof(registry)/sizeof(registry[0]); return registry;}
const char* name(Kind k) noexcept {const auto* d=descriptor(k);return d?d->id:"unknown";}
bool modulatable(Kind k,unsigned p) noexcept {
    const auto* d=descriptor(k);
    if(!d||p>=d->parameterCount||d->parameters[p].integer)return false;
    switch(k){
    case Kind::Gain:case Kind::Bias:case Kind::Ring:case Kind::Tremolo:case Kind::Echo:
    case Kind::Lowpass:case Kind::Highpass:case Kind::DCBlock:case Kind::Allpass:
    case Kind::PeakEq:case Kind::Bandpass:case Kind::Notch:case Kind::LowShelf:case Kind::HighShelf:
    case Kind::WaveShape:case Kind::HardClip:case Kind::Bitcrusher:case Kind::RateReduce:
    case Kind::Wavefolder:case Kind::Rectifier:case Kind::Slew:case Kind::Phaser:return true;
    case Kind::PaulStretch:case Kind::PhaseVocoder:case Kind::EventReverse:return p==2;
    case Kind::Vocoder:return true; // integer topology/shape excluded above
    case Kind::Wsola:return p==1;
    case Kind::SpectralFreeze:return p==0;
    case Kind::SpectralSmear:case Kind::FormantShift:return p==0||p==2;
    default:return false;
    }
}
std::size_t workspace_samples(const Effect& e,unsigned rate) noexcept {
    if(e.bypass||e.wetMix==0||!supported_rate(rate))return 0;
    const auto* d=descriptor(e.kind);if(!d)return 0;
    
    for(unsigned i=0;i<d->parameterCount;++i){
        const auto& p=d->parameters[i];if(!std::isfinite(e.parameter(i))||e.parameter(i)<p.minimum||e.parameter(i)>p.maximum)return 0;
    }
    return event_kind(e.kind)?event_workspace(e,0):spectral_kind(e.kind)?spectral_workspace(e,rate,0):e.kind==Kind::Wsola?3*wsola_points(e,rate,max_buffer_samples):local_workspace(e,rate);
}
void peak_limit(Buffer x,float ceiling) noexcept {
    if(!valid(x)||!std::isfinite(ceiling)) return;
    ceiling=std::clamp(ceiling,0.f,1.f); float peak=0;
    for(std::size_t i=0;i<x.count;++i){if(!std::isfinite(x.data[i])) x.data[i]=0; peak=std::max(peak,std::abs(x.data[i]));}
    const float g=peak>ceiling?ceiling/peak:1.f;
    if(g!=1.f)for(std::size_t i=0;i<x.count;++i) x.data[i]*=g;
}
Status plan_chain(std::size_t inputSamples,std::size_t capacity,unsigned rate,
                  const Effect* chain,std::size_t count,ChainPlan& result,const Hooks& h,
                  const TailConfig& tail,std::size_t scratchLimit) noexcept {
    result={};
    if(!supported_rate(rate)||inputSamples>capacity||capacity>max_buffer_samples||scratchLimit>max_buffer_samples||(count&&!chain)||count>max_chain_nodes||
       !std::isfinite(tail.durationMs)||tail.durationMs<0||tail.durationMs>10000||
       !std::isfinite(tail.fadeMs)||tail.fadeMs<0||tail.fadeMs>10000) return Status::Invalid;
    // Keep a single decay window, so multiple echo nodes do not accumulate silence.
    // Append immediately before the first enabled tail-producing node. Nodes later in the
    // chain deliberately see/process that window (including crop/reverse/varispeed).
    std::size_t tailNode=count;
    for(std::size_t j=0;j<count;++j){
        if(cancelled(h)) return Status::Cancelled;
        const auto e=chain[j]; const auto* d=descriptor(e.kind);
        if(!d) return Status::Invalid;
        if(!std::isfinite(e.wetMix)||e.wetMix<0||e.wetMix>100)return Status::Invalid;
        if(e.bypass||e.wetMix==0) continue;
        
        for(unsigned i=0;i<d->parameterCount;++i){
            const auto& p=d->parameters[i]; const auto v=e.parameter(i);
            const float maximum=p.nyquistBound?std::min(p.maximum,rate*0.49f):p.maximum;
            if(!std::isfinite(v)||v<p.minimum||v>maximum||(p.integer&&std::floor(v)!=v)) return Status::Invalid;
        }
        if(e.modulationCount>max_parameters||(e.modulationCount&&!e.modulation))return Status::Invalid;
        unsigned seen=0;
        for(unsigned j=0;j<e.modulationCount;++j){
            const auto& m=e.modulation[j];
            if(!modulatable(e.kind,m.parameter)||(seen&(1u<<m.parameter)))return Status::Invalid;
            seen|=1u<<m.parameter;
            const auto& p=d->parameters[m.parameter];
            const float hi=p.nyquistBound?std::min(p.maximum,rate*.49f):p.maximum;
            const auto in_range=[](float v,float lo,float hi){return std::isfinite(v)&&v>=lo&&v<=hi;};
            if(!in_range(m.from,p.minimum,hi)||!in_range(m.to,p.minimum,hi)||
               !in_range(m.frequencyHz,.01f,40.f)||!m.seed||m.seed>65535||
               !in_range(m.attackMs,.1f,1000.f)||!in_range(m.releaseMs,.1f,2000.f)||
               !in_range(m.sensitivity,.1f,32.f)||static_cast<unsigned>(m.source)>static_cast<unsigned>(ModSource::Follower)||
               static_cast<unsigned>(m.curve)>static_cast<unsigned>(ModCurve::Exponential))return Status::Invalid;
            if(m.source==ModSource::Envelope){
                if(m.pointCount<2||m.pointCount>max_mod_points||m.points[0].time!=0||m.points[m.pointCount-1].time!=1)return Status::Invalid;
                for(unsigned k=0;k<m.pointCount;++k){
                    if(!in_range(m.points[k].time,0,1)||!in_range(m.points[k].value,0,1)||
                       (k&&m.points[k].time<=m.points[k-1].time))return Status::Invalid;
                }
            }else if(m.pointCount)return Status::Invalid;
        }
        if(e.kind==Kind::Crop&&e.a>=e.b) return Status::Invalid;
        if(e.kind==Kind::Slice&&e.b>e.a) return Status::Invalid;
        if(tailNode==count&&has_tail(fold_mix(e))) tailNode=j;
    }
    const auto plan=[&](std::size_t extra) noexcept {
        std::size_t n=inputSamples,peak=n,scratch=0;
        for(std::size_t j=0;j<count;++j){
            if(cancelled(h)) return Status::Cancelled;
            const auto e=fold_mix(chain[j]);
            if(e.bypass||e.wetMix==0) continue;
            if(j==tailNode&&n){
                if(extra>capacity-n) return Status::CapacityExceeded;
                n+=extra;
            }
            peak=std::max(peak,n);
            const auto dryCount=n;
            const auto required=required_workspace(e,rate,n)+(e.wetMix<100&&e.kind!=Kind::Vocoder?n:0);
            if(required>scratchLimit)return Status::CapacityExceeded;
            scratch=std::max(scratch,required);
            if(e.kind==Kind::Crop) n=crop_last(n,e.b)-crop_first(n,e.a);
            if(e.kind==Kind::Slice){
                const auto div=static_cast<std::size_t>(e.a),idx=static_cast<std::size_t>(e.b);
                n=slice_boundary(n,idx,div)-slice_boundary(n,idx-1,div);
            }
            if(e.kind==Kind::Repeat||e.kind==Kind::PingPong||e.kind==Kind::EventRepeat){
                const auto passes=static_cast<std::size_t>(e.kind==Kind::EventRepeat?e.c:e.a);
                if(n>capacity/passes)return Status::CapacityExceeded;
                n*=passes;
            }
            if(e.kind==Kind::Rate&&e.a!=1){
                n=static_cast<std::size_t>(std::ceil(static_cast<double>(n)/e.a));
                if(n>capacity) return Status::CapacityExceeded;
            }
            if(granular(e))n=grain_length(e,rate,n);
            if(spectral(e)||wsola_active(e))n=spectral_length(e,rate,n);
            if(n>capacity)return Status::CapacityExceeded;
            if(e.wetMix<100)n=std::max(n,dryCount);
            peak=std::max(peak,n);
        }
        result={peak,scratch,n,extra,0};
        return Status::Ok;
    };
    // A chain that already exceeds capacity remains invalid. An optional tail
    // must not make an otherwise valid dry-length chain fail.
    auto rc=plan(0); if(rc!=Status::Ok) return rc;
    const auto requested=tailNode<count&&inputSamples?samples_ms(tail.durationMs,rate):0;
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
    // A failed trial must not leave the plan for a different tail.
    rc=plan(padded);
    if(rc==Status::Ok)result.requestedTailSamples=requested;
    return rc;
}
Status process(Buffer& x,Buffer s,const Effect* chain,std::size_t count,const Hooks& h,
               const TailConfig& tail,TailResult* result) noexcept {
    if(result)*result={};
    if(!valid(x))return Status::Invalid;
    ChainPlan planned{};
    const auto available=valid(s)&&s.rate==x.rate&&!overlap(s,x)?s.capacity:0;
    auto rc=plan_chain(x.count,x.capacity,x.rate,chain,count,planned,h,tail,available);
    if(rc!=Status::Ok)return rc;
    const auto padded=planned.tailSamples,requested=planned.requestedTailSamples;
    std::size_t tailNode=count;
    for(std::size_t j=0;j<count;++j)if(!chain[j].bypass&&chain[j].wetMix>0&&has_tail(fold_mix(chain[j]))){tailNode=j;break;}
    rc=check_finite(x,h); if(rc!=Status::Ok) return rc;
    std::size_t applied=0;
    for(std::size_t j=0;j<count;++j){
        if(cancelled(h)) return Status::Cancelled;
        if(chain[j].bypass||chain[j].wetMix==0) continue;
        const auto before=x.count; const auto start=h.clockUs?h.clockUs(h.user):0;
        if(j==tailNode&&padded&&x.count){
            for(std::size_t i=0;i<padded;++i){
                if(checkpoint(h,i)) return Status::Cancelled;
                x.data[x.count+i]=0;
            }
            x.count+=padded; applied=padded;
        }
        const auto effect=fold_mix(chain[j]);
        const auto baseWorkspace=required_workspace(effect,x.rate,x.count);
        const auto dryCount=x.count;
        const bool blend=effect.wetMix<100&&effect.kind!=Kind::Vocoder&&dryCount>0;
        const auto workspace=baseWorkspace+(blend?dryCount:0);
        // Keep the dry snapshot after the existing node workspace, which remains
        // reusable. Endpoint bypasses need no extra memory or blend pass.
        float* dry=blend?s.data+baseWorkspace:nullptr;
        if(blend)for(std::size_t i=0;i<dryCount;++i){
            if(checkpoint(h,i))return Status::Cancelled;
            dry[i]=x.data[i];
        }
        Buffer nodeScratch=s;
        if(blend)nodeScratch.capacity=baseWorkspace;
        SpectralStats fftStats{};EventStats eventStats{};
        rc=event_kind(chain[j].kind)?event_render(x,nodeScratch,effect,h,j,eventStats):spectral_kind(chain[j].kind)?spectral_render(x,nodeScratch,effect,h,fftStats):chain[j].kind==Kind::Wsola?wsola_render(x,nodeScratch,effect,h,fftStats):apply(x,nodeScratch,effect,h);
        if(rc==Status::Ok&&!spectral_kind(chain[j].kind)&&!already_finite(chain[j].kind)) rc=check_finite(x,h);
        std::size_t blendSamples=0;
        if(rc==Status::Ok&&blend){
            const auto wetCount=x.count;
            x.count=std::max(dryCount,wetCount);
            const float mix=chain[j].wetMix*.01f;
            // Start-aligned branches, zero padded to the longer duration.
            for(std::size_t i=0;i<x.count;++i){
                if(checkpoint(h,i)){rc=Status::Cancelled;break;}
                const float v=wet_mix(i<dryCount?dry[i]:0.f,i<wetCount?x.data[i]:0.f,mix);
                if(!std::isfinite(v)){rc=Status::NonFinite;break;}
                x.data[i]=v;
            }
            blendSamples=x.count;
        }
        const auto elapsed=h.clockUs?h.clockUs(h.user)-start:0;
        if(h.nodeComplete) h.nodeComplete(h.user,{j,chain[j].kind,before,x.count,elapsed,h.clockUs!=nullptr,rc,workspace,fftStats.size,fftStats.forward,fftStats.inverse,fftStats.wsolaFrames,fftStats.wsolaComparisons,fftStats.wsolaFilterTaps,eventStats.slices,eventStats.analysisSamples,eventStats.joins,blendSamples});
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
Status normalize_rms(Buffer x,float targetDb,float ceiling,float& gain,const Hooks& h) noexcept {
    gain=1.f;
    if(!valid(x)||!std::isfinite(targetDb)||targetDb<-40||targetDb>-10||
       !std::isfinite(ceiling)||ceiling<0||ceiling>1)return Status::Invalid;
    // Ignore silence in 20 ms blocks below -60 dBFS. A fixed gate, not LUFS,
    // avoids boosting long quiet tails. No allocation; scan + one gain pass.
    const std::size_t block=std::max<std::size_t>(1,x.rate/50);
    float peak=0; double energy=0;std::size_t active=0;
    for(std::size_t i=0;i<x.count;i+=block){
        if(cancelled(h))return Status::Cancelled;
        const auto count=std::min(block,x.count-i);
        float blockEnergy=0;
        for(std::size_t j=0;j<count;++j){
            const float v=x.data[i+j];if(!std::isfinite(v))return Status::NonFinite;
            peak=std::max(peak,std::abs(v));blockEnergy+=v*v;
        }
        // ESP32-S3 has single-precision hardware FP. Use double only once per
        // block, with a robust fallback for unusually huge intermediate values.
        double sum=blockEnergy;
        if(!std::isfinite(blockEnergy)){
            sum=0;for(std::size_t j=0;j<count;++j){const double v=x.data[i+j];sum+=v*v;}
        }
        if(sum>=1e-6*count){energy+=sum;active+=count;}
    }
    if(!active)return Status::Ok;
    const auto rms=std::sqrt(energy/active);
    gain=static_cast<float>(std::min(double(db_amp(18)),double(db_amp(targetDb))/rms));
    if(peak>0)gain=std::min(gain,ceiling/peak);
    return transform(x,h,[&](float v,std::size_t){return v*gain;});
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
    if(first)for(std::size_t i=0;i<x.count;++i){if(checkpoint(h,i)) return Status::Cancelled; x.data[i]=x.data[first+i];}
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
    // Pair sums are safe for ordinary audio; exceptionally large finite input
    // uses the generic dot path instead.
    bool pairSafe=true;
    for(std::size_t i=0;i<in.count;++i){
        if(checkpoint(h,i))return Status::Cancelled;
        const float v=in.data[i];
        if(!std::isfinite(v))return Status::NonFinite;
        pairSafe=pairSafe&&std::abs(v)<=1e30f;
    }
    if(!n){out.count=0;out.rate=target;return Status::Ok;}
    if(target==in.rate){
        for(std::size_t i=0;i<n;++i){if(checkpoint(h,i)) return Status::Cancelled;out.data[i]=in.data[i];}
    }else{
        constexpr int half=ResamplerWorkspace::taps/2;
        const float cutoff=0.45f*std::min(1.f,static_cast<float>(target)/in.rate);
        if(work.cachedCutoff!=cutoff){
            work.cachedCutoff=cutoff;
            work.cachedPhases=0;
        }
        const unsigned period=target/std::gcd(in.rate,target);
        // For common integer/rational audio ratios only 1–6 of 64 phases
        // are visited. Preserve the exact old phase mapping and coefficients.
        uint64_t required=0;
        if(period>=64)required=~uint64_t{0};
        else {
            unsigned rem=0;
            for(unsigned i=0;i<period;++i){
                required|=uint64_t{1}<<(rem*ResamplerWorkspace::phases/target);
                rem=(rem+in.rate%target)%target;
            }
        }
        if((work.cachedPhases&required)!=required){
            for(unsigned p=0;p<ResamplerWorkspace::phases;++p){
                const auto bit=uint64_t{1}<<p;
                if(!(required&bit)||(work.cachedPhases&bit))continue;
                if(cancelled(h)) return Status::Cancelled;
                float sum=0;const float frac=static_cast<float>(p)/ResamplerWorkspace::phases;
                for(unsigned k=0;k<ResamplerWorkspace::taps;++k){
                    const float t=static_cast<int>(k)-half+1-frac;
                    const float arg=2*pi*cutoff*t;
                    const float sinc=std::abs(arg)<1.e-6f?1.f:std::sin(arg)/arg;
                    const float window=0.5f+0.5f*std::cos(pi*t/half);
                    work.kernel[p][k]=2*cutoff*sinc*window;sum+=work.kernel[p][k];
                }
                const float inv=1.f/sum;
                for(unsigned k=0;k<ResamplerWorkspace::taps;++k) work.kernel[p][k]*=inv;
                work.cachedPhases|=bit;
            }
        }
        // Exact rational phase advance. Avoid per-sample 64-bit division on MCU.
        const unsigned step=in.rate/target,remStep=in.rate%target;
        // Exact short rational cycles cover every native processing rate.
        // Precompute phase and carry so no division/remainder in the hot loop.
        unsigned phases[64]{},advances[64]{};
        const bool shortCycle=period<=64;
        if(shortCycle){
            unsigned r=0;
            for(unsigned k=0;k<period;++k){
                phases[k]=r*ResamplerWorkspace::phases/target;
                r+=remStep;advances[k]=step+(r>=target);
                if(r>=target)r-=target;
            }
        }
        unsigned center=0,rem=0,phaseIndex=0;
        // For zero and half-sample phases the Hann-windowed sinc has paired
        // coefficients. Confirm equality before folding to preserve other libm
        // implementations; generic phases retain all 64 taps.
        bool sym0=pairSafe,sym32=pairSafe;
        if(required&1)for(unsigned k=0;k<31;++k)
            sym0=sym0&&work.kernel[0][k]==work.kernel[0][62-k];
        if(required&(uint64_t{1}<<32))for(unsigned k=0;k<32;++k)
            sym32=sym32&&work.kernel[32][k]==work.kernel[32][63-k];
        for(std::size_t i=0;i<n;++i){
            if(checkpoint(h,i)) return Status::Cancelled;
            const unsigned p=shortCycle?phases[phaseIndex]:rem*ResamplerWorkspace::phases/target;
            float sum=0;
            const int first=static_cast<int>(center)-half+1;
            const float* kernel=work.kernel[p];
            // Almost all samples have a contiguous interior window, so the
            // hot tap loop needs no index clamping or boundary branches.
            if(first>=0&&static_cast<std::size_t>(first)+ResamplerWorkspace::taps<=in.count){
                const float* data=in.data+first;
                // Independent partial sums unblock multiply/add pipelines.
                // The two symmetric phases nearly halve the multiplications.
                float s0=0,s1=0,s2=0,s3=0;
                if(p==32&&sym32){
                    for(unsigned k=0;k<32;k+=4){
                        s0+=(data[k]+data[63-k])*kernel[k];
                        s1+=(data[k+1]+data[62-k])*kernel[k+1];
                        s2+=(data[k+2]+data[61-k])*kernel[k+2];
                        s3+=(data[k+3]+data[60-k])*kernel[k+3];
                    }
                }else if(p==0&&sym0){
                    for(unsigned k=0;k<28;k+=4){
                        s0+=(data[k]+data[62-k])*kernel[k];
                        s1+=(data[k+1]+data[61-k])*kernel[k+1];
                        s2+=(data[k+2]+data[60-k])*kernel[k+2];
                        s3+=(data[k+3]+data[59-k])*kernel[k+3];
                    }
                    s0+=(data[28]+data[34])*kernel[28];
                    s1+=(data[29]+data[33])*kernel[29];
                    s2+=(data[30]+data[32])*kernel[30];
                    s3+=data[31]*kernel[31]+data[63]*kernel[63];
                }else{
                    for(unsigned k=0;k<64;k+=4){
                        s0+=data[k]*kernel[k];s1+=data[k+1]*kernel[k+1];
                        s2+=data[k+2]*kernel[k+2];s3+=data[k+3]*kernel[k+3];
                    }
                }
                sum=(s0+s1)+(s2+s3);
            }else{
                for(unsigned k=0;k<ResamplerWorkspace::taps;++k){
                    const int idx=std::clamp(first+static_cast<int>(k),0,static_cast<int>(in.count)-1);
                    sum+=in.data[idx]*kernel[k];
                }
            }
            if(!std::isfinite(sum)) return Status::NonFinite;
            out.data[i]=sum;
            if(shortCycle){
                center+=advances[phaseIndex];if(++phaseIndex==period)phaseIndex=0;
            }else{
                center+=step;rem+=remStep;
                if(rem>=target){rem-=target;++center;}
            }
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
        // The range is bounded to [-32768,32768]. Use explicit truncation and
        // half-away rounding (same PCM values as lround, no per-sample libm).
        const float scaled=v*32768.f;
        int q=static_cast<int>(scaled);const float frac=scaled-q;
        q+=(frac>=.5f)-(frac<=-.5f);
        out[i]=static_cast<int16_t>(std::clamp(q,-32768,32767));
    }
    return Status::Ok;
}
}


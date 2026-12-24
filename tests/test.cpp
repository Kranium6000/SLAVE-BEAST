#include "../dsp/engine.hpp"
#include "../dsp/fft.hpp"
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <set>
#include <string>
#include <vector>
using namespace soundbox;
namespace {
constexpr float tau=6.28318530718f;
struct Fixture {
    std::vector<float> samples,work;
    Buffer audio,scratch;
    Fixture(unsigned rate,std::size_t n,std::size_t cap):samples(cap),work(cap),audio{samples.data(),n,cap,rate},scratch{work.data(),0,cap,rate}{}
};
void tone(Buffer b,float hz,float amp=0.25f){
    for(std::size_t i=0;i<b.count;++i)b.data[i]=amp*std::sin(tau*hz*i/b.rate);
}
float rms(const Buffer& b,std::size_t start=0,std::size_t end=0){
    if(!end)end=b.count;
    assert(end>start&&end<=b.count);
    double sum=0; for(std::size_t i=start;i<end;++i)sum+=double(b.data[i])*b.data[i];
    return static_cast<float>(std::sqrt(sum/(end-start)));
}
void core(){
    float a[16]={1,2,3,4},s[16]={};
    Buffer x{a,4,16},tmp{s,0,16};
    const Effect rev{Kind::Reverse};
    assert(process(x,tmp,&rev,1)==Status::Ok&&a[0]==4&&a[3]==1);
    const Effect rate{Kind::Rate,0.5f};
    assert(process(x,tmp,&rate,1)==Status::Ok&&x.count==8&&a[1]==3.5f);
    Buffer small{a,8,8};
    assert(process(small,tmp,&rate,1)==Status::CapacityExceeded&&small.count==8);
    const Effect invalid{Kind::Ring,-1,1};
    assert(process(x,tmp,&invalid,1)==Status::Invalid);
    const Effect invalid_chain[]={{Kind::Gain,3},{Kind::Crop,0.9f,0.1f}};
    const float original=a[0];
    assert(process(x,tmp,invalid_chain,2)==Status::Invalid&&a[0]==original&&x.count==8);
    Effect crop{Kind::Crop,0.25f,0.75f};
    assert(process(x,tmp,&crop,1)==Status::Ok&&x.count==4);
    peak_limit(x,0.3f);
    for(std::size_t i=0;i<x.count;++i)assert(std::abs(a[i])<=0.30001f);
    Buffer overlapping{a+1,0,15};
    const Effect grain{Kind::PitchShift,7,40,1};
    assert(process(x,overlapping,&grain,1)==Status::CapacityExceeded);
    a[0]=std::numeric_limits<float>::quiet_NaN();
    assert(process(x,tmp,&rev,1)==Status::NonFinite);
    peak_limit(x,0.5f);assert(a[0]==0);
}
void parallel_mix_and_rms(){
    constexpr unsigned rate=8000;
    constexpr std::size_t n=1600,cap=rate*10;
    std::vector<float> original(n);
    for(std::size_t i=0;i<n;++i)original[i]=.08f*std::sin(tau*220*i/rate)+.03f*std::sin(tau*700*i/rate);
    std::size_t count=0;const auto* ds=descriptors(count);
    const TailConfig noTail{0,0};unsigned fused=0;
    for(std::size_t i=0;i<count;++i){
        const auto& d=ds[i];float p[max_parameters]{};
        for(unsigned j=0;j<d.parameterCount;++j)p[j]=d.parameters[j].nyquistBound?std::min(d.parameters[j].initial,rate*.49f):d.parameters[j].initial;
        Effect e{d.kind,p[0],p[1],p[2]};for(unsigned k=3;k<d.parameterCount;++k)e.parameter(k)=p[k];
        auto render=[&](float mix,ChainPlan& plan){
            e.wetMix=mix;
            assert(plan_chain(n,cap,rate,&e,1,plan,{},noTail)==Status::Ok);
            std::vector<float> wet(plan.peakSamples),scratch(std::max<std::size_t>(1,plan.scratchSamples));
            std::copy(original.begin(),original.end(),wet.begin());
            Buffer x{wet.data(),n,wet.size(),rate},w{scratch.data(),0,plan.scratchSamples,rate};
            assert(process(x,w,&e,1,{},noTail)==Status::Ok);
            assert(x.count==plan.outputSamples);
            wet.resize(x.count);return wet;
        };
        ChainPlan full,half,dry;auto w=render(100,full);auto m=render(50,half);auto z=render(0,dry);
        assert(z==original&&dry.scratchSamples==0);
        if(half.scratchSamples==full.scratchSamples)++fused;
        else assert(half.scratchSamples==full.scratchSamples+n);
        assert(m.size()==std::max(n,w.size()));
        for(std::size_t j=0;j<m.size();++j){
            const auto v=.5f*(j<n?original[j]:0)+.5f*(j<w.size()?w[j]:0);
            assert(std::abs(m[j]-v)<1e-5f);
        }
    }
    assert(fused>=19);
    Fixture f(rate,n,n+rate);tone(f.audio,220,.02f);
    float gain=0;
    assert(normalize_rms(f.audio,-24,1,gain)==Status::Ok&&gain>1);
    assert(std::abs(rms(f.audio)-std::pow(10.f,-24.f/20))<.001f);
    std::fill_n(f.audio.data,n,0.f);
    assert(normalize_rms(f.audio,-24,1,gain)==Status::Ok&&gain==1);
    f.audio.data[0]=.9f;
    assert(normalize_rms(f.audio,-12,.3f,gain)==Status::Ok&&f.audio.data[0]<=.30001f);
    Effect echo{Kind::Echo,10,.5f};echo.wetMix=0;
    ChainPlan plan;assert(plan_chain(n,cap,rate,&echo,1,plan)==Status::Ok&&plan.tailSamples==0&&plan.scratchSamples==0);
    echo.wetMix=50;assert(plan_chain(n,cap,rate,&echo,1,plan)==Status::Ok&&plan.tailSamples==rate);
    echo.wetMix=101;assert(plan_chain(n,cap,rate,&echo,1,plan)==Status::Invalid);
    Fixture limiter(rate,4,4);std::fill_n(limiter.audio.data,4,.9f);
    Effect e{Kind::Limiter,-6,50,6};
    assert(process(limiter.audio,limiter.scratch,&e,1)==Status::Ok);
    assert(std::abs(limiter.audio.data[0]-1.f)<.0001f);
}
void vocoder_tests(unsigned rate){
    const auto n=rate/2;
    Effect e{Kind::Vocoder,12,110,0};
    e.parameter(4)=6;e.parameter(5)=65;e.parameter(7)=1;e.parameter(8)=.3f;
    Buffer none{nullptr,0,0,rate};
    Fixture f(rate,n,n),g(rate,n,n);
    assert(process(f.audio,none,&e,1)==Status::Ok&&rms(f.audio)==0);
    tone(f.audio,440);tone(g.audio,440);
    assert(process(f.audio,none,&e,1)==Status::Ok);
    assert(process(g.audio,none,&e,1)==Status::Ok);
    assert(f.samples==g.samples&&rms(f.audio,n/2)>.005f);
    tone(g.audio,440);e.c=3;
    assert(process(g.audio,none,&e,1)==Status::Ok&&g.samples!=f.samples);
    e.a=24;e.c=1;e.wetMix=35;
    ModLane lanes[4]{};
    for(unsigned j=0;j<4;++j){auto& m=lanes[j];m.parameter=j==0?1:j+2;m.pointCount=2;
        m.points[0]={0,0};m.points[1]={1,1};}
    lanes[0].from=70;lanes[0].to=200;
    lanes[1].from=0;lanes[1].to=80;
    lanes[2].from=1;lanes[2].to=40;
    lanes[3].from=5;lanes[3].to=150;
    e.modulation=lanes;e.modulationCount=4;
    tone(g.audio,440);ChainPlan plan{};
    assert(plan_chain(n,n,rate,&e,1,plan)==Status::Ok&&plan.scratchSamples==0);
    assert(process(g.audio,none,&e,1)==Status::Ok);
    e.a=25;assert(plan_chain(n,n,rate,&e,1,plan)==Status::Invalid);
}
void registry_test(){
    std::size_t n=0;const auto* d=descriptors(n);
    assert(n==58);
    std::set<std::string> ids;
    for(std::size_t i=0;i<n;++i){
        assert(ids.insert(d[i].id).second);
        assert(d[i].version>0&&d[i].parameterCount<=max_parameters&&std::string(name(d[i].kind))==d[i].id);
        for(unsigned j=0;j<d[i].parameterCount;++j){
            auto& p=d[i].parameters[j]; assert(p.minimum<=p.initial&&p.initial<=p.maximum);
        }
    }
    assert(std::string(name(static_cast<Kind>(999)))=="unknown");
}
void trim_tests(unsigned rate){
    Fixture f(rate,rate*2,rate*2);
    // Quiet background, two distinct events and an internal pause.
    for(std::size_t i=0;i<f.audio.count;++i)f.samples[i]=(i&1)?0.0004f:-0.0004f;
    for(std::size_t i=rate/2;i<3*rate/4;++i)f.samples[i]=0.12f;
    for(std::size_t i=rate;i<3*rate/2;++i)f.samples[i]=-0.15f;
    TrimResult tr;TrimConfig tc;
    assert(trim(f.audio,tc,tr)==Status::Ok&&!tr.silent);
    assert(tr.first>=rate*44/100 && tr.first<=rate*46/100);
    assert(tr.last>=rate*154/100 && tr.last<=rate*156/100);
    assert(f.audio.count==tr.last-tr.first);
    assert(std::abs(f.samples[rate*85/100-tr.first])<0.001f);
    assert(f.samples[rate*60/100-tr.first]>0.1f);
    // Silence, all-active quiet sound and single short transient.
    Fixture silence(rate,rate,rate);
    assert(trim(silence.audio,tc,tr)==Status::Ok&&tr.silent&&silence.audio.count==0);
    Fixture quiet(rate,rate,rate);tone(quiet.audio,220,.005f);
    assert(trim(quiet.audio,tc,tr)==Status::Ok&&!tr.silent&&quiet.audio.count==rate);
    Fixture click(rate,rate,rate);click.samples[rate/2]=0.9f;
    assert(trim(click.audio,tc,tr)==Status::Ok&&!tr.silent&&tr.first<rate/2&&tr.last>rate/2);
    assert(click.samples[rate/2-tr.first]>0.8f);
    // Noise below threshold, no playback.
    Fixture noise(rate,rate,rate);
    for(std::size_t i=0;i<noise.samples.size();++i)noise.samples[i]=(i&1)?0.0005f:-0.0005f;
    assert(trim(noise.audio,tc,tr)==Status::Ok&&tr.silent);
}
void filter_tests(unsigned rate){
    const Effect echo{Kind::Echo,10,0.5f};Fixture f(rate,rate/10,rate/10);
    f.samples[0]=1;assert(process(f.audio,f.scratch,&echo,1)==Status::Ok);
    assert(f.samples[rate/100]==0.5f&&f.samples[rate/50]==0.25f);
    Fixture lp(rate,rate,rate);tone(lp.audio,3000);
    const auto orig=rms(lp.audio,rate/4);
    const Effect low{Kind::Lowpass,200};assert(process(lp.audio,lp.scratch,&low,1)==Status::Ok);
    assert(rms(lp.audio,rate/4)<orig*0.15f);
    Fixture hp(rate,rate,rate);tone(hp.audio,100);
    const Effect high{Kind::Highpass,1000};assert(process(hp.audio,hp.scratch,&high,1)==Status::Ok);
    assert(rms(hp.audio,rate/4)<0.025f);
    Fixture ap(rate,rate,rate);tone(ap.audio,440);
    const float dry=rms(ap.audio,rate/4);const Effect all{Kind::Allpass,0.7f,1};
    assert(process(ap.audio,ap.scratch,&all,1)==Status::Ok);
    assert(std::abs(rms(ap.audio,rate/4)/dry-1)<0.01f);
    Fixture eq(rate,rate,rate);tone(eq.audio,800,0.05f);
    const float eqdry=rms(eq.audio,rate/4);const Effect boost{Kind::PeakEq,800,12,1};
    assert(process(eq.audio,eq.scratch,&boost,1)==Status::Ok);
    assert(std::abs(rms(eq.audio,rate/4)/eqdry-3.981f)<0.05f);
    const Effect bad{Kind::Lowpass,float(rate)/2};
    assert(process(eq.audio,eq.scratch,&bad,1)==Status::Invalid);
    const Effect shape{Kind::WaveShape,10,1};
    assert(process(eq.audio,eq.scratch,&shape,1)==Status::Ok);
    for(auto x:eq.samples)assert(std::isfinite(x)&&std::abs(x)<1);
}
void tail_tests(unsigned rate){
    const Effect echo{Kind::Echo,100,.85f}, bypassed{Kind::Echo,100,.85f,0,true},
                 zero{Kind::Echo,100,0}, gain{Kind::Gain,1};
    const auto n=rate/10;
    TailResult tail{};
    Fixture f(rate,n,n+rate);
    std::fill_n(f.samples.begin(),n,.5f);
    assert(process(f.audio,f.scratch,&echo,1,{},{},&tail)==Status::Ok);
    assert(f.audio.count==n+rate&&tail.requestedSamples==rate&&tail.paddedSamples==rate);
    assert(tail.fadeSamples==n&&f.samples[n]>.4f&&f.samples[n+8*n]>.05f);
    assert(f.samples.back()==0.f&&f.samples[f.audio.count-2]>0.f);
    // Dry, zero-feedback, bypassed, empty and explicitly disabled tails.
    for(const auto e:{gain,bypassed,zero}){
        Fixture dry(rate,n,n+rate);dry.samples[0]=1;
        assert(process(dry.audio,dry.scratch,&e,1,{},{},&tail)==Status::Ok);
        assert(dry.audio.count==n&&tail.requestedSamples==0);
    }
    Fixture empty(rate,0,rate);
    assert(process(empty.audio,empty.scratch,&echo,1,{},{},&tail)==Status::Ok&&empty.audio.count==0);
    Fixture disabled(rate,n,n+rate);
    assert(process(disabled.audio,disabled.scratch,&echo,1,{},TailConfig{0,100},&tail)==Status::Ok&&disabled.audio.count==n);
    // Multiple echo nodes share the window, rather than adding one second each.
    Fixture multi(rate,n,n+rate*2);multi.samples[0]=.5f;
    const Effect two[]={echo,echo};
    assert(process(multi.audio,multi.scratch,two,2,{},{},&tail)==Status::Ok&&multi.audio.count==n+rate);
    // Capacity limit shortens the optional tail, including later varispeed.
    Fixture limited(rate,rate/2,rate*2);
    std::fill_n(limited.samples.begin(),rate/2,.5f);
    const Effect stretch[]={echo,{Kind::Rate,.5f}};
    assert(process(limited.audio,limited.scratch,stretch,2,{},{},&tail)==Status::Ok);
    assert(tail.requestedSamples==rate&&tail.paddedSamples==rate/2&&limited.audio.count==rate*2);
    assert(limited.samples.back()==0);
    Fixture exact(rate,rate,rate);
    assert(process(exact.audio,exact.scratch,&echo,1,{},{},&tail)==Status::Ok);
    assert(exact.audio.count==rate&&tail.paddedSamples==0);
    Fixture invalid(rate,rate,rate);
    assert(process(invalid.audio,invalid.scratch,stretch,2,{},{},&tail)==Status::CapacityExceeded);
    assert(invalid.audio.count==rate);
}
void sample_edit_tests(unsigned rate){
    // Repeat and ping-pong exact order/decay, no extra scratch required.
    const Effect repeat{Kind::Repeat,3,.5f,0},pong{Kind::PingPong,3,1,0};
    Fixture r(rate,3,9),p(rate,3,9);
    r.samples[0]=p.samples[0]=1;r.samples[1]=p.samples[1]=2;r.samples[2]=p.samples[2]=3;
    Buffer noScratch{nullptr,0,0,rate};
    assert(process(r.audio,noScratch,&repeat,1)==Status::Ok&&r.audio.count==9);
    const float expected[]={1,2,3,.5f,1,1.5f,.25f,.5f,.75f};
    assert(std::equal(r.samples.begin(),r.samples.end(),expected));
    assert(process(p.audio,noScratch,&pong,1)==Status::Ok&&p.audio.count==9);
    const float ping[]={1,2,3,3,2,1,1,2,3};
    assert(std::equal(p.samples.begin(),p.samples.end(),ping));
    const auto block=rate/100;
    Fixture seam(rate,block,2*block);std::fill_n(seam.samples.begin(),block,.5f);
    const Effect faded{Kind::Repeat,2,1,3};
    assert(process(seam.audio,noScratch,&faded,1)==Status::Ok);
    assert(seam.samples[block-1]==0&&seam.samples[block]==0&&seam.samples[block/2]==.5f);
    Fixture st(rate,7*block+block/2,8*block);
    for(std::size_t i=0;i<st.audio.count;++i)st.samples[i]=float(i/block+1);
    const Effect stutter{Kind::Stutter,10,3,0};
    assert(process(st.audio,noScratch,&stutter,1)==Status::Ok&&st.audio.count==7*block+block/2);
    for(std::size_t i=0;i<st.audio.count;++i)assert(st.samples[i]==float((i/block/3)*3+1));
    Fixture sl(rate,11,11);
    for(std::size_t i=0;i<11;++i)sl.samples[i]=float(i);
    const Effect slice{Kind::Slice,4,3,0};
    assert(process(sl.audio,noScratch,&slice,1)==Status::Ok&&sl.audio.count==3);
    assert(sl.samples[0]==5&&sl.samples[1]==6&&sl.samples[2]==7);
    // Shuffle seeded, exactly a permutation of full slices; final partial stays.
    Fixture sh(rate,8*block+block/2,9*block),sh2(rate,8*block+block/2,9*block),sh3(rate,8*block+block/2,9*block);
    for(std::size_t i=0;i<sh.audio.count;++i)sh.samples[i]=sh2.samples[i]=sh3.samples[i]=float(i/block+1);
    const Effect shuffle{Kind::Shuffle,10,123,0},other{Kind::Shuffle,10,456,0};
    assert(process(sh.audio,noScratch,&shuffle,1)==Status::Ok);
    assert(process(sh2.audio,noScratch,&shuffle,1)==Status::Ok&&sh.samples==sh2.samples);
    assert(process(sh3.audio,noScratch,&other,1)==Status::Ok&&sh.samples!=sh3.samples);
    std::set<int> seen;
    for(std::size_t i=0;i<8;++i){
        seen.insert(static_cast<int>(sh.samples[i*block]));
        for(std::size_t k=0;k<block;++k)assert(sh.samples[i*block+k]==sh.samples[i*block]);
    }
    assert(seen.size()==8&&sh.samples[8*block]==9);
    for(const auto e:{repeat,pong,shuffle,stutter,slice}){
        Fixture empty(rate,0,8);
        assert(process(empty.audio,noScratch,&e,1)==Status::Ok&&empty.audio.count==0);
    }
    Fixture shortSlice(rate,1,1);
    const Effect first{Kind::Slice,4,1,0};
    assert(process(shortSlice.audio,noScratch,&first,1)==Status::Ok&&shortSlice.audio.count==0);
    Fixture tooLong(rate,3,8);tooLong.samples[0]=.5f;
    const Effect chain[]={{Kind::Gain,3},repeat};
    assert(process(tooLong.audio,noScratch,chain,2)==Status::CapacityExceeded);
    assert(tooLong.audio.count==3&&tooLong.samples[0]==.5f);
    const Effect fractional{Kind::Repeat,2.5f,1,0},badSlice{Kind::Slice,3,4,0};
    assert(process(tooLong.audio,noScratch,&fractional,1)==Status::Invalid);
    assert(process(tooLong.audio,noScratch,&badSlice,1)==Status::Invalid);
    // Tail preflight respects repeat expansion downstream.
    Fixture tail(rate,rate/2,2*rate);
    const Effect combo[]={{Kind::Echo,100,.5f},{Kind::Repeat,2,1,0}};
    TailResult tr{};
    assert(process(tail.audio,noScratch,combo,2,{},{},&tr)==Status::Ok&&tr.paddedSamples==rate/2&&tail.audio.count==2*rate);
}
void expanded_tests(unsigned rate){
    std::size_t count=0;const auto* ds=descriptors(count);
    // Exercise every new module at default and both parameter extremes.
    for(std::size_t k=17;k<count;++k){
        const auto& d=ds[k];
        if(d.category==std::string("spectral")||d.kind==Kind::Wsola||d.kind==Kind::EventReverse)continue; // dedicated preflight tests below
        for(int variant=-1;variant<=static_cast<int>(2*d.parameterCount);++variant){
            float p[max_parameters]={};
            for(unsigned j=0;j<d.parameterCount;++j){
                const auto& param=d.parameters[j];
                const float hi=param.nyquistBound?std::min(param.maximum,rate*.49f):param.maximum;
                p[j]=std::min(param.initial,hi);
                if(variant>=0&&static_cast<unsigned>(variant/2)==j)
                    p[j]=(variant&1)?hi:param.minimum;
            }
            Effect e{d.kind,p[0],p[1],p[2]};for(unsigned k=3;k<d.parameterCount;++k)e.parameter(k)=p[k];
            Fixture f(rate,rate/5,rate*3);
            tone(f.audio,440,.25f);
            TailResult tail{};
            assert(workspace_samples(e,rate)<=f.scratch.capacity);
            assert(process(f.audio,f.scratch,&e,1,{},{},&tail)==Status::Ok);
            assert(f.audio.count<=f.audio.capacity&&f.audio.count>0);
            for(std::size_t i=0;i<f.audio.count;++i)assert(std::isfinite(f.samples[i]));
        }
    }
    const Effect rv{Kind::Reverb,1,1.2f,1},comb{Kind::Comb,10,.5f,1};
    Fixture impulse(rate,rate/10,rate*2);impulse.samples[0]=.5f;
    TailResult tail;
    assert(process(impulse.audio,impulse.scratch,&rv,1,{},{},&tail)==Status::Ok);
    assert(tail.paddedSamples==rate&&impulse.audio.count==rate+rate/10);
    assert(rms(impulse.audio,rate/10,rate/2)>1e-6f&&impulse.samples[impulse.audio.count-1]==0);
    Fixture shortWork(rate,rate/10,rate*2);shortWork.samples[0]=.5f;
    Buffer tiny{shortWork.work.data(),0,1,rate};
    const Effect needsScratch[]={{Kind::Gain,2},rv};
    assert(process(shortWork.audio,tiny,needsScratch,2)==Status::CapacityExceeded&&shortWork.samples[0]==.5f);
    Fixture delays(rate,rate/10,rate*2);delays.samples[0]=.5f;
    assert(process(delays.audio,delays.scratch,&comb,1)==Status::Ok);
    assert(delays.samples[rate/100]>.49f&&delays.samples[rate/50]>.24f);
    Fixture notch(rate,rate,rate);
    tone(notch.audio,1000,.25f);const Effect nf{Kind::Notch,1000,3};
    assert(process(notch.audio,notch.scratch,&nf,1)==Status::Ok);
    assert(rms(notch.audio,rate/2)<.002f);
    Fixture bp(rate,rate,rate);tone(bp.audio,1000,.25f);
    const Effect bpf{Kind::Bandpass,1000,3};
    assert(process(bp.audio,bp.scratch,&bpf,1)==Status::Ok);
    assert(std::abs(rms(bp.audio,rate/2)-.25f/std::sqrt(2.f))<.003f);
    Fixture dc(rate,rate,rate);std::fill(dc.samples.begin(),dc.samples.end(),.5f);
    const Effect dcblock{Kind::DCBlock,20};
    assert(process(dc.audio,dc.scratch,&dcblock,1)==Status::Ok&&rms(dc.audio,rate/2)<1e-4f);
    Fixture limited(rate,rate,rate);tone(limited.audio,330,1.f);
    const Effect limiter{Kind::Limiter,-6,50};
    assert(process(limited.audio,limited.scratch,&limiter,1)==Status::Ok);
    for(auto x:limited.samples)assert(std::abs(x)<.502f);
    Fixture hold(rate,8,8);for(unsigned i=0;i<8;++i)hold.samples[i]=float(i)/8;
    const Effect reduce{Kind::RateReduce,rate/4.f,1};
    assert(process(hold.audio,hold.scratch,&reduce,1)==Status::Ok);
    for(unsigned i=0;i<8;++i)assert(hold.samples[i]==(i<4?0.f:.5f));
    Fixture silence(rate,rate/10,rate/10);
    const Effect even{Kind::Chebyshev,4,1,1};
    assert(process(silence.audio,silence.scratch,&even,1)==Status::Ok);
    for(auto x:silence.samples)assert(x==0);
    // Fused finite checks still detect overflow immediately rather than passing it on.
    Fixture overflow(rate,1,1);overflow.samples[0]=std::numeric_limits<float>::max();
    const Effect gain{Kind::Gain,4};
    assert(process(overflow.audio,overflow.scratch,&gain,1)==Status::NonFinite);
}
void grain_tests(unsigned rate){
    const std::size_t n=rate/4;
    Buffer noScratch{nullptr,0,0,rate};
    // Varispeed now works with zero scratch and matches an immutable reference.
    for(float ratio:{.5f,.73f,.99999f,1.00001f,1.4f,2.f}){
        Fixture f(rate,n,n*3);tone(f.audio,317);
        const auto source=f.samples;
        Effect e{Kind::Rate,ratio};
        ChainPlan plan{};
        assert(plan_chain(n,f.audio.capacity,rate,&e,1,plan)==Status::Ok&&plan.scratchSamples==0);
        const auto expected=static_cast<std::size_t>(std::ceil(n/static_cast<double>(ratio)));
        assert(process(f.audio,noScratch,&e,1)==Status::Ok&&f.audio.count==expected&&plan.outputSamples==expected);
        for(std::size_t i=0;i<expected;++i){
            const auto p=std::min(static_cast<float>(n-1),i*ratio);
            const auto k=static_cast<std::size_t>(p);
            const auto j=std::min(k+1,n-1);
            const float ref=source[k]+(p-k)*(source[j]-source[k]);
            assert(std::abs(f.samples[i]-ref)<1e-6f);
        }
    }
    const Effect chain[]={{Kind::TimeStretch,2,50,1},{Kind::PitchShift,12,50,1},{Kind::GrainFreeze,.5f,60,.2f}};
    Fixture f(rate,n,rate*2);tone(f.audio,440);
    ChainPlan plan{};
    assert(plan_chain(n,f.audio.capacity,rate,chain,3,plan)==Status::Ok);
    assert(plan.scratchSamples==2*n&&plan.peakSamples==2*n&&plan.outputSamples==rate/5);
    const auto orig=f.samples;
    Buffer tooSmall{f.work.data(),0,plan.scratchSamples-1,rate};
    assert(process(f.audio,tooSmall,chain,3)==Status::CapacityExceeded&&f.samples==orig);
    Buffer exact{f.work.data(),0,plan.scratchSamples,rate};
    assert(process(f.audio,exact,chain,3)==Status::Ok&&f.audio.count==plan.outputSamples);
    assert(rms(f.audio)>0.01f);
    // Complementary windows preserve constant amplitude even for very short takes.
    for(std::size_t length:{1u,3u,41u}){
        Fixture a(rate,length,rate);
        std::fill_n(a.samples.data(),length,.25f);
        const Effect freeze{Kind::GrainFreeze,.5f,200,.1f};
        assert(process(a.audio,a.scratch,&freeze,1)==Status::Ok);
        assert(a.audio.count==rate/10);
        for(std::size_t i=0;i<a.audio.count;++i)assert(std::abs(a.samples[i]-.25f)<1e-6f);
    }
    Fixture cloud1(rate,n,n),cloud2(rate,n,n);tone(cloud1.audio,440);tone(cloud2.audio,440);
    const Effect cloud{Kind::GrainCloud,200,30,.8f};
    assert(process(cloud1.audio,cloud1.scratch,&cloud,1)==Status::Ok);
    assert(process(cloud2.audio,cloud2.scratch,&cloud,1)==Status::Ok);
    assert(cloud1.samples==cloud2.samples);
    // Pitch changes without duration change: coherent sinusoid fixture.
    Fixture pitch(rate,rate,rate);tone(pitch.audio,400);
    const Effect octave{Kind::PitchShift,12,50,1};
    assert(process(pitch.audio,pitch.scratch,&octave,1)==Status::Ok&&pitch.audio.count==rate);
    unsigned crossings=0;
    for(std::size_t i=rate/4+1;i<rate*3/4;++i)
        if(pitch.samples[i-1]<0&&pitch.samples[i]>=0)++crossings;
    assert(crossings>=390&&crossings<=410);
}
ModLane ramp(unsigned parameter,float from,float to){
    ModLane m{};m.parameter=parameter;m.from=from;m.to=to;m.pointCount=2;
    m.points[0]={0,0};m.points[1]={1,1};return m;
}
void modulation_tests(unsigned rate){
    const std::size_t n=rate/4;
    Buffer none{nullptr,0,0,rate};
    // Every advertised parameter is processed at both endpoints, at all rates.
    std::size_t dc=0;const auto* ds=descriptors(dc);unsigned targets=0;
    for(std::size_t j=0;j<dc;++j){
        const auto& d=ds[j];
        if(d.category==std::string("spectral")||d.kind==Kind::Wsola||d.kind==Kind::EventReverse)continue;
        for(unsigned k=0;k<d.parameterCount;++k){
            if(!modulatable(d.kind,k))continue;
            ++targets;
            float vals[max_parameters]={};
            for(unsigned p=0;p<d.parameterCount;++p){
                const auto& q=d.parameters[p];vals[p]=q.nyquistBound?std::min(q.initial,rate*.49f):q.initial;
            }
            const auto& p=d.parameters[k];
            const float hi=p.nyquistBound?std::min(p.maximum,rate*.49f):p.maximum;
            auto mod=ramp(k,p.minimum,hi);
            Effect e{d.kind,vals[0],vals[1],vals[2],false,&mod,1};for(unsigned k=3;k<d.parameterCount;++k)e.parameter(k)=vals[k];
            Fixture f(rate,n,rate*2);tone(f.audio,317,.2f);
            ChainPlan plan{};
            assert(plan_chain(n,f.audio.capacity,rate,&e,1,plan)==Status::Ok);
            assert(plan.scratchSamples==0);
            assert(process(f.audio,none,&e,1)==Status::Ok&&f.audio.count==plan.outputSamples);
            for(std::size_t z=0;z<f.audio.count;++z)assert(std::isfinite(f.samples[z]));
        }
    }
    assert(targets==51);
    // Exact envelope endpoints and multi-point peak; works even if base is static identity.
    auto gain=ramp(0,0,2);gain.pointCount=3;gain.points[1]={.5f,1};gain.points[2]={1,0};
    Effect g{Kind::Gain,1,0,0,false,&gain,1};
    Fixture f(rate,n,n);std::fill_n(f.samples.data(),n,.25f);
    assert(process(f.audio,none,&g,1)==Status::Ok);
    assert(f.samples[0]==0&&std::abs(f.samples.back())<1e-6f&&std::abs(f.samples[n/2]-.5f)<.01f);
    // All eight source types produce deterministic, bounded output.
    for(unsigned source=0;source<=static_cast<unsigned>(ModSource::Follower);++source){
        ModLane m=ramp(0,0,2);m.source=static_cast<ModSource>(source);m.frequencyHz=8;
        if(m.source!=ModSource::Envelope)m.pointCount=0;
        Fixture a(rate,n,n),b(rate,n,n);
        std::fill_n(a.samples.data(),n,.25f);b.samples=a.samples;b.audio.data=b.samples.data();
        Effect e{Kind::Gain,1,0,0,false,&m,1};
        assert(process(a.audio,none,&e,1)==Status::Ok&&process(b.audio,none,&e,1)==Status::Ok);
        assert(a.samples==b.samples);
        for(float v:a.samples)assert(v>=0&&v<=.500001f);
        if(m.source==ModSource::Follower)assert(a.samples[n-1]>a.samples[0]+.05f);
    }
    // A frequency sweep must increase ring-carrier zero crossing rate, while a
    // simultaneous wet ramp can activate a node whose static mix is zero.
    ModLane lanes[]={ramp(0,60,1200),ramp(1,1,1)};
    Effect ring{Kind::Ring,75,0,0,false,lanes,2};
    Fixture a(rate,rate,rate);std::fill_n(a.samples.data(),rate,.25f);
    assert(process(a.audio,none,&ring,1)==Status::Ok);
    unsigned first=0,last=0;
    for(std::size_t i=1;i<a.audio.count;++i)if(a.samples[i-1]<0&&a.samples[i]>=0){
        if(i<rate/4)++first;
        if(i>=3*rate/4)++last;
    }
    assert(first>20&&last>first*3);
    // A modulated zero-feedback echo must still get its shared tail.
    auto feedback=ramp(1,.4f,.4f);
    Effect echo{Kind::Echo,10,0,0,false,&feedback,1};
    Fixture impulse(rate,n,n+rate);impulse.samples[0]=1;
    TailResult tail{};
    assert(process(impulse.audio,none,&echo,1,{}, {},&tail)==Status::Ok&&tail.paddedSamples==rate);
    assert(impulse.samples[rate/100]>.39f);
    // Reject invalid lanes before touching audio, including unsupported
    // length changes, duplicates, out-of-range values and unordered points.
    Fixture bad(rate,n,n);tone(bad.audio,300);const auto original=bad.samples;
    Effect badNode{Kind::Rate,1,0,0,false,&gain,1};
    assert(process(bad.audio,none,&badNode,1)==Status::Invalid&&bad.samples==original);
    ModLane duplicate[]={ramp(0,0,1),ramp(0,0,2)};
    Effect two{Kind::Gain,1,0,0,false,duplicate,2};
    assert(process(bad.audio,none,&two,1)==Status::Invalid&&bad.samples==original);
    auto invalid=ramp(0,0,5);Effect wrong{Kind::Gain,1,0,0,false,&invalid,1};
    assert(process(bad.audio,none,&wrong,1)==Status::Invalid&&bad.samples==original);
    invalid.to=1;invalid.points[1].time=0;
    assert(process(bad.audio,none,&wrong,1)==Status::Invalid&&bad.samples==original);
    Fixture one(rate,1,1);one.samples[0]=.25f;auto fixed=ramp(0,1,2);
    Effect single{Kind::Gain,1,0,0,false,&fixed,1};
    assert(process(one.audio,none,&single,1)==Status::Ok&&one.samples[0]==.25f);
    Fixture empty(rate,0,1);assert(process(empty.audio,none,&single,1)==Status::Ok&&empty.audio.count==0);
}
void fft_tests(){
    // Complex DFT comparison, round-trip and normalization.
    constexpr unsigned size=16;float roots[size]{},z[2*size]{},original[2*size]{};
    fft::Plan plan{size,roots};
    assert(plan.prepare()==Status::Ok);
    for(unsigned i=0;i<2*size;++i)z[i]=original[i]=.2f*std::sin(.83f*i)+.1f*std::cos(.42f*i);
    assert(plan.transform(z,false)==Status::Ok);
    for(unsigned k=0;k<size;++k){
        double re=0,im=0;
        for(unsigned j=0;j<size;++j){
            const double p=-6.283185307179586*j*k/size,c=std::cos(p),s=std::sin(p);
            re+=original[2*j]*c-original[2*j+1]*s;im+=original[2*j]*s+original[2*j+1]*c;
        }
        assert(std::abs(z[2*k]-re)<1e-5&&std::abs(z[2*k+1]-im)<1e-5);
    }
    assert(plan.transform(z,true)==Status::Ok);
    for(unsigned i=0;i<2*size;++i)assert(std::abs(z[i]-original[i])<1e-6);
    fft::Plan bad{15,roots};assert(bad.prepare()==Status::Invalid);
    // Large FFT round-trip (complex input) exercises all radix stages.
    for(unsigned n:{256u,1024u,4096u,8192u}){
        std::vector<float> r(n),x(n*2),o(n*2);
        fft::Plan p{n,r.data()};assert(p.prepare()==Status::Ok);
        for(unsigned i=0;i<2*n;++i)x[i]=o[i]=.2f*std::sin(.063f*i)+.2f*std::cos(.79f*i);
        assert(p.transform(x.data(),false)==Status::Ok&&p.transform(x.data(),true)==Status::Ok);
        for(unsigned i=0;i<2*n;++i)assert(std::abs(x[i]-o[i])<2e-6);
    }
}
void fft_node(void* p,const NodeMetrics& m){*static_cast<NodeMetrics*>(p)=m;}
float harmonic(const Buffer& b,float hz,std::size_t start,std::size_t end){
    double re=0,im=0;
    for(std::size_t i=start;i<end;++i){const double phase=6.283185307179586*hz*i/b.rate;
        re+=b.data[i]*std::cos(phase);im+=b.data[i]*std::sin(phase);}
    return static_cast<float>(std::hypot(re,im)*2/(end-start));
}
void spectral_tests(unsigned rate){
    const std::size_t n=rate/4;
    // Preflight exact scratch, including FFT buffers and output expansions.
    // Exercise defaults and each parameter extreme independently.
    std::size_t dc=0;const auto* ds=descriptors(dc);unsigned targets=0;
    for(std::size_t j=0;j<dc;++j){
        const auto& d=ds[j];if(std::string(d.category)!="spectral")continue;
        for(int variant=-1;variant<9;++variant){
            float v[3]={};ModLane mod{};
            for(unsigned k=0;k<3;++k){
                const auto& p=d.parameters[k];v[k]=p.initial;
                if(variant>=0&&variant<6&&static_cast<unsigned>(variant/2)==k)v[k]=(variant&1)?p.maximum:p.minimum;
            }
            Effect e{d.kind,v[0],v[1],v[2]};
            if(variant>=6){const unsigned k=variant-6;if(!modulatable(d.kind,k))continue;
                ++targets;mod=ramp(k,d.parameters[k].minimum,d.parameters[k].maximum);e.modulation=&mod;e.modulationCount=1;}
            const auto capacity=rate*13u;
            const auto length=e.kind==Kind::PaulStretch&&e.a>32?rate/8:n;
            ChainPlan plan{};assert(plan_chain(length,capacity,rate,&e,1,plan)==Status::Ok);
            std::vector<float> a(plan.peakSamples),scratch(std::max<std::size_t>(1,plan.scratchSamples));
            Buffer x{a.data(),length,a.size(),rate},s{scratch.data(),0,plan.scratchSamples,rate};tone(x,440);
            NodeMetrics m{};Hooks hooks{&m,nullptr,nullptr,fft_node};
            assert(process(x,s,&e,1,hooks)==Status::Ok&&x.count==plan.outputSamples);
            assert(m.scratchSamples==plan.scratchSamples);
            if(m.fftSize){
                assert(m.fftSize>=256&&m.fftSize<=8192&&m.fftInverseFrames>0&&m.fftForwardFrames>0);
                const auto hop=m.fftSize/(e.kind==Kind::PhaseVocoder?4:2);
                assert(m.fftInverseFrames==(x.count-1+hop-1)/hop+1+(e.kind==Kind::PhaseVocoder?2:0));
                if(e.kind==Kind::SpectralFreeze&&!e.modulationCount)assert(m.fftForwardFrames==1);
            }
            for(std::size_t i=0;i<x.count;++i)assert(std::isfinite(a[i]));
        }
    }
    assert(targets==7);
    // Identity STFT reconstruction through the active formant path with
    // an automation lane whose endpoints span zero but whose envelope is .5.
    Fixture id(rate,rate/2,rate*6);tone(id.audio,731,.25f);
    const auto orig=id.samples;
    auto zero=ramp(0,-12,12);zero.points[0].value=zero.points[1].value=.5f;
    const Effect unity{Kind::FormantShift,-4,80,1,false,&zero,1};
    assert(process(id.audio,id.scratch,&unity,1)==Status::Ok);
    for(std::size_t i=0;i<id.audio.count;++i)assert(std::abs(id.samples[i]-orig[i])<3e-6f);
    // Paulstretch random phase preserves duration ratio, spectral energy and determinism.
    Fixture p(rate,n,rate*6),q(rate,n,rate*6);tone(p.audio,440);tone(q.audio,440);
    const Effect stretch{Kind::PaulStretch,3,100,0};
    assert(process(p.audio,p.scratch,&stretch,1)==Status::Ok&&p.audio.count==3*n);
    assert(process(q.audio,q.scratch,&stretch,1)==Status::Ok&&p.samples==q.samples);
    assert(rms(p.audio,n/2,2*n)>.01f);
    // Fixed spectral freeze does not allocate another full copy or analyze per frame.
    const Effect freeze{Kind::SpectralFreeze,.5f,55,1};
    ChainPlan s1{},s2{};
    assert(plan_chain(n,rate*3,rate,&freeze,1,s1)==Status::Ok);
    assert(plan_chain(rate*2,rate*3,rate,&freeze,1,s2)==Status::Ok&&s1.scratchSamples==s2.scratchSamples);
    Fixture f(rate,rate,rate*6);tone(f.audio,440);NodeMetrics fm{};Hooks fh{&fm,nullptr,nullptr,fft_node};
    assert(process(f.audio,f.scratch,&freeze,1,fh)==Status::Ok&&f.audio.count==rate);
    assert(fm.fftForwardFrames==1&&fm.fftInverseFrames>1&&rms(f.audio,rate/4,rate*3/4)>.01f);
    // Time-smear carries magnitude energy into the shared silence window.
    Fixture smeared(rate,n,rate*6);tone(smeared.audio,440);
    Effect sm{Kind::SpectralSmear,900,60,1};TailResult t{};
    assert(process(smeared.audio,smeared.scratch,&sm,1,{},{},&t)==Status::Ok&&t.paddedSamples==rate);
    assert(rms(smeared.audio,n+rate/8,n+rate/3)>.001f);
    // Formant warp changes the harmonic envelope without moving harmonic locations.
    Fixture voice(rate,rate,rate*6);
    for(std::size_t i=0;i<rate;++i)voice.samples[i]=.16f*std::sin(tau*600*i/rate)+.035f*std::sin(tau*1200*i/rate);
    const Effect up{Kind::FormantShift,12,100,1};
    assert(process(voice.audio,voice.scratch,&up,1)==Status::Ok);
    const auto low=harmonic(voice.audio,600,rate/4,rate*3/4),high=harmonic(voice.audio,1200,rate/4,rate*3/4);
    assert(high>low&&high>.02f);
    // Reject insufficient scratch and cap before touching samples.
    Fixture tiny(rate,n,n);tone(tiny.audio,440);const auto original=tiny.samples;
    assert(process(tiny.audio,tiny.scratch,&stretch,1)==Status::CapacityExceeded&&tiny.samples==original);
    // No FFT for silence of zero length, disabled, or exact neutral formant.
    Fixture empty(rate,0,1);NodeMetrics em{};Hooks eh{&em,nullptr,nullptr,fft_node};
    assert(process(empty.audio,empty.scratch,&stretch,1,eh)==Status::Ok&&empty.audio.count==0&&em.fftSize==0);
    Effect neutral{Kind::FormantShift,0,100,1};
    assert(process(tiny.audio,tiny.scratch,&neutral,1)==Status::Ok&&tiny.samples==original);
    // A one-sample clip and modulation follower remain finite.
    auto follower=ramp(0,0,1);follower.source=ModSource::Follower;follower.pointCount=0;
    const Effect follow{Kind::SpectralFreeze,.5f,30,.1f,false,&follower,1};
    ChainPlan onePlan{};assert(plan_chain(1,rate,rate,&follow,1,onePlan)==Status::Ok);
    std::vector<float> a(rate,.25f),w(onePlan.scratchSamples);
    Buffer one{a.data(),1,a.size(),rate},scratch{w.data(),0,w.size(),rate};
    assert(process(one,scratch,&follow,1)==Status::Ok&&one.count==rate/10);
    for(std::size_t i=0;i<one.count;++i)assert(std::isfinite(a[i]));
}
struct EventCapture {
    NodeMetrics metrics{};
    std::size_t node=0;unsigned count=0;float cuts[max_event_slices+1]{};
};
void event_metrics(void* p,const NodeMetrics& m){static_cast<EventCapture*>(p)->metrics=m;}
void event_cuts(void* p,std::size_t node,const float* cuts,unsigned count){
    auto& c=*static_cast<EventCapture*>(p);assert(count<=max_event_slices+1);
    c.node=node;c.count=count;std::copy_n(cuts,count,c.cuts);
}
void event_tests(unsigned rate){
    const auto n=rate*6/5;
    std::vector<float> original(n,0.f);
    unsigned eidx=0;
    for(float start:{.04f,.30f,.62f,.91f}){
        const auto first=static_cast<std::size_t>(std::round(start*rate));
        for(std::size_t j=0;j<rate*45/1000;++j)
            original[first+j]=(.2f+.1f*eidx)*std::sin(tau*(220+100*eidx)*j/rate);
        ++eidx;
    }
    const auto fill=[&](Fixture& f){std::copy(original.begin(),original.end(),f.samples.begin());};
    const auto test_map=[&](const EventCapture& c){
        assert(c.metrics.eventSlices==4&&c.count==5&&c.cuts[0]==0&&c.cuts[4]==n);
        for(unsigned j=1;j<4;++j){
            const float expected[]={0,.30f,.62f,.91f};
            assert(std::abs(c.cuts[j]/rate-expected[j])<.009f);
        }
        assert(c.metrics.eventAnalysisSamples>=n*2);
    };
    EventCapture c{};Hooks hooks{&c,nullptr,nullptr,event_metrics,event_cuts};
    const auto scope=TailConfig{0,0};
    Effect repeat{Kind::EventRepeat,.65f,60,3};
    Fixture f(rate,n,n*3);fill(f);
    ChainPlan plan{};
    assert(plan_chain(n,n*3,rate,&repeat,1,plan,{},scope)==Status::Ok);
    assert(plan.scratchSamples==max_event_slices+1&&plan.outputSamples==n*3);
    std::vector<float> work(plan.scratchSamples);
    Buffer w{work.data(),0,work.size(),rate};
    assert(process(f.audio,w,&repeat,1,hooks,scope)==Status::Ok&&f.audio.count==n*3);
    test_map(c);assert(c.metrics.eventJoins==8);
    // Compare the entire unchanged interior of every repeated event. No lost
    // audio or overwrite, including the first repeat of an overlapping region.
    const std::size_t fade=rate/500+1;
    for(unsigned j=0;j<4;++j){
        const auto start=static_cast<std::size_t>(c.cuts[j]),len=static_cast<std::size_t>(c.cuts[j+1])-start;
        for(unsigned p=0;p<3;++p)for(std::size_t k=p?fade:0;k<len;++k)
            assert(f.samples[start*3+p*len+k]==original[start+k]);
    }
    Effect shuf{Kind::EventShuffle,.65f,60,17};
    Fixture sh(rate,n,n*2),sh2(rate,n,n*2);fill(sh);fill(sh2);
    assert(plan_chain(n,n*2,rate,&shuf,1,plan)==Status::Ok&&plan.scratchSamples==n+2*max_event_slices+1);
    assert(process(sh.audio,sh.scratch,&shuf,1,hooks,scope)==Status::Ok&&sh.audio.count==n);
    test_map(c);assert(process(sh2.audio,sh2.scratch,&shuf,1,{},scope)==Status::Ok&&sh.samples==sh2.samples);
    assert(!std::equal(original.begin(),original.end(),sh.samples.begin()));
    // Verify that shuffle concatenates full unequal slices, not equal divisions.
    unsigned order[]={0,1,2,3};uint32_t seed=17;
    for(unsigned j=3;j>0;--j){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;std::swap(order[j],order[seed%(j+1)]);}
    std::size_t out=0;
    for(unsigned idx:order){
        const auto start=static_cast<std::size_t>(c.cuts[idx]),len=static_cast<std::size_t>(c.cuts[idx+1])-start;
        for(std::size_t k=fade;k<len;++k)assert(sh.samples[out+k]==original[start+k]);
        out+=len;
    }
    assert(out==n);
    Effect stutter{Kind::EventStutter,.65f,60,4};
    Fixture st(rate,n,n);fill(st);
    assert(process(st.audio,w,&stutter,1,hooks,scope)==Status::Ok&&st.audio.count==n);
    test_map(c);assert(c.metrics.eventJoins>0);
    for(unsigned j=0;j<4;++j){
        const auto start=static_cast<std::size_t>(c.cuts[j]),len=static_cast<std::size_t>(c.cuts[j+1])-start,chunk=(len+3)/4;
        for(std::size_t k=0;k<len;++k)if(k%chunk>=fade)assert(st.samples[start+k]==original[start+k%chunk]);
    }
    Effect rev{Kind::EventReverse,.65f,60,1};
    Fixture r(rate,n,n);fill(r);
    assert(process(r.audio,w,&rev,1,hooks,scope)==Status::Ok);
    test_map(c);
    for(unsigned j=0;j<4;++j){
        const auto start=static_cast<std::size_t>(c.cuts[j]),len=static_cast<std::size_t>(c.cuts[j+1])-start;
        for(std::size_t k=fade;k<len;++k)assert(r.samples[start+k]==original[start+len-1-k]);
    }
    auto lane=ramp(2,0,1);rev.modulation=&lane;rev.modulationCount=1;
    Fixture mod(rate,n,n);fill(mod);
    assert(plan_chain(n,n,rate,&rev,1,plan)==Status::Ok&&plan.scratchSamples==2*max_event_slices+1);
    assert(process(mod.audio,mod.scratch,&rev,1,hooks,scope)==Status::Ok);
    test_map(c);
    assert(std::equal(original.begin(),original.begin()+static_cast<std::size_t>(c.cuts[1]),mod.samples.begin()));
    assert(mod.samples!=r.samples);
    // Every modulation source must stay finite and bounded.
    for(unsigned k=0;k<=static_cast<unsigned>(ModSource::Follower);++k){
        lane.source=static_cast<ModSource>(k);lane.pointCount=k==0?2:0;
        fill(mod);assert(process(mod.audio,mod.scratch,&rev,1,{},scope)==Status::Ok);
        for(auto v:mod.samples)assert(std::isfinite(v));
    }
    // Silence and steady tone are single region, not artificial beat grids.
    Fixture silence(rate,rate,rate*2),steady(rate,rate,rate*2);tone(steady.audio,440);
    auto steadyDry=steady.samples;
    assert(process(silence.audio,silence.scratch,&shuf,1,hooks,scope)==Status::Ok&&c.metrics.eventSlices==1);
    assert(process(steady.audio,steady.scratch,&shuf,1,hooks,scope)==Status::Ok&&c.metrics.eventSlices==1&&steady.samples==steadyDry);
    // Capacity and scratch failures preflight before modifying the original.
    Fixture tiny(rate,n,n);fill(tiny);const auto dry=tiny.samples;
    Buffer missing{nullptr,0,0,rate};
    assert(process(tiny.audio,missing,&repeat,1)==Status::CapacityExceeded&&tiny.samples==dry);
    assert(process(tiny.audio,missing,&shuf,1)==Status::CapacityExceeded&&tiny.samples==dry);
    Effect neutral{Kind::EventReverse,.65f,60,0};
    assert(process(tiny.audio,missing,&neutral,1)==Status::Ok&&tiny.samples==dry);
    // Cancel after analysis but before any rewriting; retain the dry take.
    bool stop=false;
    Hooks cancelHooks{&stop,[](void* v){return *static_cast<bool*>(v);},nullptr,nullptr,
        [](void* v,std::size_t,const float*,unsigned){*static_cast<bool*>(v)=true;}};
    Fixture cancelledTake(rate,n,n*3);fill(cancelledTake);
    auto before=cancelledTake.samples;
    assert(process(cancelledTake.audio,cancelledTake.scratch,&repeat,1,cancelHooks,scope)==Status::Cancelled);
    assert(cancelledTake.audio.count==n&&cancelledTake.samples==before);
    Effect chain[]={repeat,{Kind::Crop,.25f,.75f},{Kind::EventStutter,.8f,45,6}};
    Fixture downstream(rate,n,n*3);fill(downstream);
    assert(plan_chain(n,n*3,rate,chain,3,plan,{},scope)==Status::Ok);
    assert(process(downstream.audio,downstream.scratch,chain,3,{},scope)==Status::Ok&&downstream.audio.count==plan.outputSamples);
    // Empty and one-sample input remain valid.
    Fixture empty(rate,0,1);
    assert(process(empty.audio,missing,&repeat,1)==Status::Ok&&empty.audio.count==0);
    Fixture one(rate,1,3);one.samples[0]=.23f;
    assert(process(one.audio,w,&repeat,1)==Status::Ok&&one.audio.count==3);
    assert(one.samples[0]==.23f&&one.samples[1]==.23f&&one.samples[2]==.23f);
    if(rate==8000){
        // Bounded map leaves the remainder as a final complete slice.
        Fixture dense(rate,rate*30,rate*31);
        for(std::size_t i=0;i<dense.audio.count;i+=rate/12)
            for(std::size_t j=0;j<std::min<std::size_t>(rate/100,dense.audio.count-i);++j)dense.samples[i+j]=.8f*std::sin(tau*800*j/rate);
        Effect max{Kind::EventStutter,1,20,2};
        assert(process(dense.audio,w,&max,1,hooks,scope)==Status::Ok);
        assert(c.metrics.eventSlices==max_event_slices&&c.cuts[c.count-1]==dense.audio.count);
    }
}
void time_pitch_tests(unsigned rate){
    const std::size_t n=rate/2;
    const Buffer noScratch{nullptr,0,0,rate};
    // Ratio and semitones are independent. Compare the fundamental using
    // a projection over a central region where window-boundary effects are absent.
    for(float ratio:{.5f,1.f,1.5f,4.f})for(float semitones:{-12.f,0.f,12.f}){
        Effect e{Kind::Wsola,ratio,semitones,40};
        Fixture f(rate,n,rate*3);tone(f.audio,400);
        const auto dry=f.samples;
        ChainPlan plan{};assert(plan_chain(n,f.audio.capacity,rate,&e,1,plan)==Status::Ok);
        assert(plan.outputSamples==static_cast<std::size_t>(n*ratio));
        if(ratio==1&&semitones==0)assert(plan.scratchSamples==0);else assert(plan.scratchSamples>n&&plan.scratchSamples<=n+3*250);
        NodeMetrics m{};Hooks hooks{&m,nullptr,nullptr,fft_node};
        assert(process(f.audio,f.scratch,&e,1,hooks)==Status::Ok&&f.audio.count==plan.outputSamples);
        if(ratio==1&&semitones==0){assert(f.samples==dry&&m.wsolaFrames==0);continue;}
        assert(m.wsolaFrames>0&&m.wsolaComparisons>0);
        if(semitones>0)assert(m.wsolaFilterTaps>0);else assert(m.wsolaFilterTaps==0);
        const auto lo=f.audio.count/4,hi=f.audio.count*3/4;
        const float target=400*std::exp2(semitones/12);
        assert(harmonic(f.audio,target,lo,hi)>.12f);
    }
    for(float ratio:{.5f,1.5f,3.f}){
        Effect e{Kind::PhaseVocoder,ratio,110,0};
        Fixture f(rate,n,rate*3);tone(f.audio,400);
        NodeMetrics m{};Hooks hooks{&m,nullptr,nullptr,fft_node};
        assert(process(f.audio,f.scratch,&e,1,hooks)==Status::Ok&&f.audio.count==static_cast<std::size_t>(n*ratio));
        assert(m.fftForwardFrames==m.fftInverseFrames&&m.fftSize);
        assert(harmonic(f.audio,400,f.audio.count/4,f.audio.count*3/4)>.10f);
    }
    // A modulated pitch sweep stays precisely one take long. Use a constant
    // plateau at each end to test the audible targets, not merely finiteness.
    auto lane=ramp(1,-12,12);lane.pointCount=4;
    lane.points[0]={0,0};lane.points[1]={.35f,0};lane.points[2]={.65f,1};lane.points[3]={1,1};
    Effect sweep{Kind::Wsola,1,0,40,false,&lane,1};
    Fixture f(rate,rate,rate*2);tone(f.audio,400);
    assert(process(f.audio,f.scratch,&sweep,1)==Status::Ok&&f.audio.count==rate);
    assert(harmonic(f.audio,200,rate/10,rate/4)>.12f);
    assert(harmonic(f.audio,800,rate*3/4,rate*9/10)>.12f);
    // Capacity and overlap are rejected before touching original samples.
    Effect stretch{Kind::Wsola,4,0,40};
    Fixture tiny(rate,n,n);tone(tiny.audio,400);const auto original=tiny.samples;
    assert(process(tiny.audio,noScratch,&stretch,1)==Status::CapacityExceeded&&tiny.samples==original);
    // Neutral mode requires no scratch; short and empty clips remain bounded.
    Effect neutral{Kind::Wsola,1,0,40},pn{Kind::PhaseVocoder,1,80,1};
    assert(process(tiny.audio,noScratch,&neutral,1)==Status::Ok&&tiny.samples==original);
    assert(process(tiny.audio,noScratch,&pn,1)==Status::Ok&&tiny.samples==original);
    for(auto effect:{stretch,Effect{Kind::Wsola,.5f,-12,20},Effect{Kind::PhaseVocoder,2,80,1}}){
        Fixture shortClip(rate,1,rate);shortClip.samples[0]=.25f;
        assert(process(shortClip.audio,shortClip.scratch,&effect,1)==Status::Ok);
        assert(shortClip.audio.count>=1);
        for(std::size_t i=0;i<shortClip.audio.count;++i)assert(std::isfinite(shortClip.samples[i]));
        Fixture empty(rate,0,1);assert(process(empty.audio,noScratch,&effect,1)==Status::Ok&&empty.audio.count==0);
    }
    // Nonperiodic transient remains localized (no severe discontinuity); the
    // alignment window is bounded, so repeated renders must be identical.
    Fixture a(rate,n,rate*3),b(rate,n,rate*3);
    for(std::size_t i=0;i<n;++i)a.samples[i]=b.samples[i]=(i>n/3&&i<n/3+rate/100)?.5f*std::sin(tau*800*i/rate):0;
    Effect t{Kind::Wsola,2,0,40};
    assert(process(a.audio,a.scratch,&t,1)==Status::Ok);
    assert(process(b.audio,b.scratch,&t,1)==Status::Ok&&a.samples==b.samples);
    assert(rms(a.audio,n/2,n)>.005f);
    // Parameter extremes with exactly preflighted scratch.
    for(float grain:{20.f,100.f})for(float pitch:{-12.f,12.f}){
        Effect e{Kind::Wsola,1.7f,pitch,grain};ChainPlan p{};
        assert(plan_chain(n,rate*3,rate,&e,1,p)==Status::Ok);
        std::vector<float> audio(p.peakSamples),work(p.scratchSamples);
        Buffer x{audio.data(),n,audio.size(),rate},s{work.data(),0,work.size(),rate};
        tone(x,300);assert(process(x,s,&e,1)==Status::Ok&&x.count==p.outputSamples);
    }
}
void src_equivalence(){
    for(unsigned inputRate:{8000u,12000u,16000u,24000u,32000u,44100u,48000u})
    for(unsigned outputRate:{8000u,12000u,16000u,24000u,32000u,48000u}){
        if(inputRate==outputRate)continue;
        for(std::size_t length:{1u,37u,913u}){
            std::vector<float> in(length),out((length*outputRate+inputRate-1)/inputRate);
            for(std::size_t i=0;i<length;++i)in[i]=.6f*std::sin(.22f*i)+.1f*std::cos(.51f*i);
            Buffer x{in.data(),length,length,inputRate},y{out.data(),0,out.size(),outputRate};
            ResamplerWorkspace workspace{};
            assert(resample(x,y,outputRate,workspace)==Status::Ok);
            for(std::size_t i=0;i<out.size();++i){
                const auto center=i*inputRate/outputRate;
                const auto phase=(i*inputRate%outputRate)*64/outputRate;
                float expected=0;
                for(int k=0;k<64;++k){
                    auto index=std::clamp(static_cast<int>(center)+k-31,0,static_cast<int>(length)-1);
                    expected+=in[index]*workspace.kernel[phase][k];
                }
                assert(std::abs(out[i]-expected)<2e-6f);
            }
        }
    }
    // Every quantization threshold and its neighboring representable floats.
    std::vector<float> samples;for(int q=-32768;q<32767;++q){
        const float v=(q+.5f)/32768.f;
        samples.push_back(std::nextafter(v,-1.f));samples.push_back(v);samples.push_back(std::nextafter(v,1.f));
    }
    std::vector<int16_t> pcm(samples.size());
    Buffer x{samples.data(),samples.size(),samples.size(),48000};
    assert(float_to_pcm16(x,pcm.data(),pcm.size())==Status::Ok);
    for(std::size_t i=0;i<samples.size();++i)
        assert(pcm[i]==std::clamp(std::lround(samples[i]*32768.f),-32768L,32767L));
}
void conversion(){
    ResamplerWorkspace workspace{};
    Fixture source(48000,48000,48000);tone(source.audio,1000);
    Fixture target(24000,0,48000);
    assert(resample(source.audio,target.audio,24000,workspace)==Status::Ok);
    assert(target.audio.count==24000&&target.audio.rate==24000);
    assert(workspace.cachedPhases==1);
    Fixture cold(24000,0,48000);ResamplerWorkspace fresh{};
    assert(resample(source.audio,cold.audio,24000,fresh)==Status::Ok);
    assert(std::equal(target.samples.begin(),target.samples.begin()+24000,cold.samples.begin()));
    assert(resample(source.audio,target.audio,24000,workspace)==Status::Ok);
    assert(std::equal(target.samples.begin(),target.samples.begin()+24000,cold.samples.begin()));
    assert(std::abs(rms(target.audio,1000,23000)/rms(source.audio,2000,46000)-1)<0.02f);
    // A frequency above target Nyquist must not become an audible alias.
    tone(source.audio,18000);
    assert(resample(source.audio,target.audio,24000,workspace)==Status::Ok);
    assert(rms(target.audio,1000,23000)<0.002f);
    tone(source.audio,14000);
    assert(resample(source.audio,target.audio,8000,workspace)==Status::Ok);
    assert(target.audio.count==8000&&rms(target.audio,300,7700)<0.003f);
    // Upsampling cutoffs match: reuse the previously computed phase, add
    // missing phases, and compare the result against a fresh cache.
    Fixture low(16000,16000,16000),up(48000,0,48000);tone(low.audio,1200);
    assert(resample(low.audio,up.audio,48000,workspace)==Status::Ok);
    assert(workspace.cachedPhases==((uint64_t{1}<<0)|(uint64_t{1}<<21)|(uint64_t{1}<<42)));
    Fixture half(24000,24000,24000),up2(48000,0,48000);tone(half.audio,1200);
    assert(resample(half.audio,up.audio,48000,workspace)==Status::Ok);
    assert(workspace.cachedPhases& (uint64_t{1}<<32));
    ResamplerWorkspace fresh2{};
    assert(resample(half.audio,up2.audio,48000,fresh2)==Status::Ok);
    assert(up.samples==up2.samples);
    Fixture tiny(48000,0,1);
    assert(resample(source.audio,tiny.audio,24000,workspace)==Status::CapacityExceeded&&tiny.audio.count==0);
    assert(resample(source.audio,source.audio,24000,workspace)==Status::Invalid);
    source.audio.count=0;assert(resample(source.audio,target.audio,24000,workspace)==Status::Ok&&target.audio.count==0);
    const int16_t pcm[]={-32768,-1,0,1,32767};float a[5]={};int16_t b[5]={};
    Buffer floatbuf{a,0,5};
    assert(pcm16_to_float(pcm,5,floatbuf,16000)==Status::Ok&&floatbuf.rate==16000&&a[0]==-1);
    assert(float_to_pcm16(floatbuf,b,5)==Status::Ok);
    assert(std::equal(pcm,pcm+5,b));
    assert(float_to_pcm16(floatbuf,b,5,0.25f)==Status::Ok&&b[0]==-8192&&b[4]==8192);
}
struct TestState {int checks=0,limit=0,metrics=0;uint64_t clock=0;};
bool stop(void* p){auto& s=*static_cast<TestState*>(p);return ++s.checks>=s.limit;}
uint64_t fakeclock(void* p){auto& s=*static_cast<TestState*>(p);return ++s.clock;}
void onnode(void* p,const NodeMetrics& m){
    auto& s=*static_cast<TestState*>(p);++s.metrics;
    assert(m.measured&&m.elapsedUs==1&&m.status==Status::Ok&&m.inputSamples==m.outputSamples);
}
void hooks_test(){
    Fixture f(24000,24000,30000);tone(f.audio,440);
    Effect chain[]={{Kind::Gain,2},{Kind::Reverse},{Kind::Ring,75,1,0,true}};
    TestState state; state.limit=100000;
    Hooks hooks{&state,stop,fakeclock,onnode};
    assert(process(f.audio,f.scratch,chain,3,hooks)==Status::Ok&&state.metrics==2);
    state.checks=0;state.limit=32;hooks.nodeComplete=nullptr;
    assert(process(f.audio,f.scratch,chain,3,hooks)==Status::Cancelled);
}
void bench(unsigned rate){
    Fixture f(rate,rate*8,rate*16);tone(f.audio,220,0.5f);
    Effect chain[]={{Kind::Rate,0.75f},{Kind::Ring,65,0.8f},{Kind::Echo,180,0.4f},{Kind::Reverse},{Kind::PeakEq,800,6,0.7f},{Kind::WaveShape,3,0.4f}};
    const auto t=std::chrono::steady_clock::now();
    assert(process(f.audio,f.scratch,chain,6)==Status::Ok);
    peak_limit(f.audio,0.3f);
    const auto ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-t).count();
    std::cout<<rate<<" Hz host-only chain: "<<ms<<" ms, "<<f.audio.count<<" samples\n";
}
}
int main(){
    core();registry_test();parallel_mix_and_rms();src_equivalence();conversion();hooks_test();fft_tests();
    for(unsigned rate:{48000u,32000u,24000u,16000u,12000u,8000u}){vocoder_tests(rate);trim_tests(rate);filter_tests(rate);tail_tests(rate);sample_edit_tests(rate);expanded_tests(rate);grain_tests(rate);modulation_tests(rate);spectral_tests(rate);time_pitch_tests(rate);event_tests(rate);}
    std::cout<<"Core, registry, rate-aware filtering/delay, effect tails, sample manipulation, expanded DSP, trim, resampling, PCM conversion, cancellation and bounds: PASS\n";
    for(unsigned rate:{48000u,24000u,16000u,8000u})bench(rate);
}


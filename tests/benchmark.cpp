#include "engine.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <vector>
#include <cassert>
using namespace soundbox;
using Clock=std::chrono::steady_clock;
template<class F> double median(F run,unsigned times=9){
    std::vector<double> data;
    for(unsigned i=0;i<times;++i)data.push_back(run());
    std::sort(data.begin(),data.end());return data[data.size()/2];
}
double elapsed(Clock::time_point t){return std::chrono::duration<double,std::milli>(Clock::now()-t).count();}
int main(){
    for(const unsigned rate:{24000u,48000u}){
        std::vector<float> input(rate*8),audio(rate*16),scratch(rate*16);
        for(std::size_t i=0;i<input.size();++i)input[i]=.25f*std::sin(6.2831853f*230*i/rate);
        const Effect chain[]={{Kind::Rate,.75f},{Kind::Ring,65,.8f},{Kind::Echo,180,.4f},{Kind::Reverse},{Kind::PeakEq,800,6,.7f},{Kind::WaveShape,3,.4f}};
        const double ms=median([&]{
            std::copy(input.begin(),input.end(),audio.begin());
            Buffer x{audio.data(),input.size(),audio.size(),rate},s{scratch.data(),0,scratch.size(),rate};
            const auto t=Clock::now();const auto rc=process(x,s,chain,6);const auto time=elapsed(t);
            if(rc!=Status::Ok)std::abort();
            return time;
        });
        std::cout<<"common chain "<<rate<<" Hz: "<<ms<<" ms\n";
        // Per-node baseline and new nodes, independently with identical input.
        std::size_t n=0;const auto* ds=descriptors(n);
        for(std::size_t i=0;i<n;++i){
            Effect e{ds[i].kind};float vals[max_parameters]={};
            for(unsigned j=0;j<ds[i].parameterCount;++j){
                const auto& p=ds[i].parameters[j];vals[j]=p.nyquistBound?std::min(p.initial,rate*.49f):p.initial;
            }
            for(unsigned j=0;j<ds[i].parameterCount;++j)e.parameter(j)=vals[j];
            std::cout<<"  "<<ds[i].id<<" "<<median([&]{
                std::copy(input.begin(),input.end(),audio.begin());
                Buffer x{audio.data(),input.size(),audio.size(),rate},s{scratch.data(),0,scratch.size(),rate};
                const auto t=Clock::now();const auto rc=process(x,s,&e,1);const auto time=elapsed(t);
                if(rc!=Status::Ok)std::abort();
                return time;
            },5)<<" ms\n";
        }
    }
    std::vector<float> input(24000*8),output(48000*8);
    for(std::size_t i=0;i<input.size();++i)input[i]=.25f*std::sin(6.2831853f*230*i/24000);
    ResamplerWorkspace workspace{};
    Buffer in{input.data(),input.size(),input.size(),24000},out{output.data(),0,output.size(),48000};
    std::cout<<"SRC 24→48 kHz: "<<median([&]{
        const auto t=Clock::now();const auto rc=resample(in,out,48000,workspace);const auto time=elapsed(t);
        if(rc!=Status::Ok)std::abort();
        return time;
    })<<" ms\n";
    // Cold setup cost includes a short clip and fresh workspace each run.
    // The sample count and rate match between engine versions.
    for(unsigned rate:{8000u,16000u,24000u,32000u}){
        std::vector<float> a(4800,.2f),b(4800);
        const auto ms=median([&]{
            ResamplerWorkspace cold;
            Buffer x{a.data(),a.size(),a.size(),48000},y{b.data(),0,b.size(),rate};
            const auto t=Clock::now();
            if(resample(x,y,rate,cold)!=Status::Ok)std::abort();
            return elapsed(t);
        },101);
        std::cout<<"48→"<<rate<<" Hz cold SRC, 100 ms input: "<<ms*1000<<" us\n";
    }
    for(unsigned rate:{24000u,48000u}){
        std::vector<float> a(rate*8,.2f);
        ModLane mod[2]{};
        mod[0].parameter=0;mod[0].from=45;mod[0].to=1500;mod[0].pointCount=2;
        mod[0].points[0]={0,0};mod[0].points[1]={1,1};
        mod[1].parameter=1;mod[1].source=ModSource::Sine;mod[1].from=.2f;mod[1].to=1;mod[1].frequencyHz=3;
        for(unsigned lanes:{0u,1u,2u}){
            Effect e{Kind::Ring,75,1,0,false,mod,lanes};
            double ms=median([&]{
                std::fill(a.begin(),a.end(),.2f);
                Buffer x{a.data(),a.size(),a.size(),rate},none{nullptr,0,0,rate};
                const auto t=Clock::now();
                if(process(x,none,&e,1)!=Status::Ok)std::abort();
                return elapsed(t);
            });
            std::cout<<"Ring "<<rate<<" Hz, "<<lanes<<" modulation lanes: "<<ms<<" ms\n";
        }
    }
}


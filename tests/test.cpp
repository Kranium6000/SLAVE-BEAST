#include "../dsp/engine.hpp"
#include <cassert>
#include <chrono>
#include <cmath>
#include <iostream>
#include <vector>
using namespace soundbox;
int main() {
    float a[16]={1,2,3,4}, s[16]={};
    Buffer x{a,4,16}, tmp{s,0,16};
    const Effect rev{Kind::Reverse};
    assert(process(x,tmp,&rev,1)==Status::Ok && a[0]==4 && a[3]==1);
    const Effect rate{Kind::Rate,0.5f};
    assert(process(x,tmp,&rate,1)==Status::Ok && x.count==8 && a[1]==3.5f);
    Buffer small{a,8,8};
    assert(process(small,tmp,&rate,1)==Status::CapacityExceeded && small.count==8);
    const Effect invalid{Kind::Ring,-1,1};
    assert(process(x,tmp,&invalid,1)==Status::Invalid);
    peak_limit(x,0.3f);
    for(size_t i=0;i<x.count;i++) assert(std::abs(a[i])<=0.30001f);
    std::cout << "Core tests passed\n";
    std::vector<float> sample(sample_rate*16), work(sample_rate*16);
    Buffer audio{sample.data(),sample_rate*8,sample.size()}, scratch{work.data(),0,work.size()};
    const Effect chain[]={{Kind::Rate,0.75f},{Kind::Ring,65,0.8f},{Kind::Echo,180,0.4f},{Kind::Reverse}};
    for(size_t i=0;i<audio.count;i++) sample[i]=0.5f*std::sin(6.2831853f*220*i/sample_rate);
    auto start=std::chrono::steady_clock::now();
    assert(process(audio,scratch,chain,4)==Status::Ok);
    peak_limit(audio,0.3f);
    auto ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
    std::cout<<"Host-only benchmark: "<<ms<<" ms, "<<audio.count<<" output samples\n";
}

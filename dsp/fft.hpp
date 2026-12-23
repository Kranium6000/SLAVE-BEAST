#pragma once
#include "engine.hpp"
#include <cmath>

namespace soundbox::fft {
// Portable radix-2 complex FFT. Interleaved float pairs, caller-owned table
// of N floats (N/2 complex roots). Inverse includes 1/N normalization.
struct Plan {
    unsigned size;
    float* roots;
    static constexpr float pi=3.14159265358979323846f;
    Status prepare(const Hooks& h={}) const noexcept {
        if(size<2||size>8192||(size&(size-1))||!roots)return Status::Invalid;
        for(unsigned k=0;k<size/2;++k){
            if((k&1023u)==0&&h.cancelled&&h.cancelled(h.user))return Status::Cancelled;
            const float p=-2*pi*k/size;
            roots[2*k]=std::cos(p);roots[2*k+1]=std::sin(p);
        }
        return Status::Ok;
    }
    Status transform(float* z,bool inverse,const Hooks& h={}) const noexcept {
        if(size<2||size>8192||(size&(size-1))||!roots||!z)return Status::Invalid;
        for(unsigned i=1,j=0;i<size;++i){
            if((i&1023u)==0&&h.cancelled&&h.cancelled(h.user))return Status::Cancelled;
            unsigned bit=size>>1;
            for(;j&bit;bit>>=1)j^=bit;
            j^=bit;
            if(i<j){
                const float re=z[2*i],im=z[2*i+1];
                z[2*i]=z[2*j];z[2*i+1]=z[2*j+1];z[2*j]=re;z[2*j+1]=im;
            }
        }
        for(unsigned len=2;len<=size;len*=2){
            if(h.cancelled&&h.cancelled(h.user))return Status::Cancelled;
            const unsigned half=len/2,stride=size/len;
            for(unsigned base=0;base<size;base+=len){
                for(unsigned j=0;j<half;++j){
                    const unsigned k=j*stride,a=2*(base+j),b=a+len;
                    const float wr=roots[2*k],wi=inverse?-roots[2*k+1]:roots[2*k+1];
                    const float br=z[b],bi=z[b+1],ar=z[a],ai=z[a+1];
                    const float tr=wr*br-wi*bi,ti=wr*bi+wi*br;
                    z[a]=ar+tr;z[a+1]=ai+ti;z[b]=ar-tr;z[b+1]=ai-ti;
                }
            }
        }
        if(inverse){
            const float scale=1.f/size;
            for(unsigned i=0;i<2*size;++i)z[i]*=scale;
        }
        return Status::Ok;
    }
    // Random unit vectors can reuse the already built roots instead of
    // calculating a sin/cos pair for every bin of every synthesis frame.
    void unit(unsigned k,float& re,float& im) const noexcept {
        k&=size-1;
        const float sign=k>=size/2?-1.f:1.f;
        k&=(size/2-1);
        re=sign*roots[2*k];im=sign*roots[2*k+1];
    }
};
}

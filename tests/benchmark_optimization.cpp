#include "engine.hpp"
#include "fft.hpp"
#include <vector>
#include <chrono>
#include <iostream>
#include <algorithm>
#include <cmath>
#include <cstdlib>
using namespace soundbox;
using Clock=std::chrono::steady_clock;
template<class F> void bench(const char* name,F f,int times=15){
 std::vector<double> results; for(int i=0;i<times;++i){auto t=Clock::now();f();results.push_back(std::chrono::duration<double,std::milli>(Clock::now()-t).count());}
 std::sort(results.begin(),results.end()); std::cout<<name<<" "<<results[results.size()/2]<<" ms\n";
}
int main(){
 std::vector<float> a(48000*8),b(48000*16),upsampled(48000*8);std::vector<int16_t> pcm(a.size());
 for(size_t i=0;i<a.size();++i)a[i]=.2f*std::sin(.03f*i)+.1f*std::sin(.14f*i);
 ResamplerWorkspace w{};
 for(unsigned r:{8000u,12000u,16000u,24000u,32000u}){
  Buffer x{a.data(),a.size(),a.size(),48000},y{b.data(),0,b.size(),r};
  std::string label="SRC 48->"+std::to_string(r/1000);bench(label.c_str(),[&]{if(resample(x,y,r,w)!=Status::Ok)std::abort();});
  Buffer out{upsampled.data(),0,upsampled.size(),48000};label="SRC "+std::to_string(r/1000)+"->48";bench(label.c_str(),[&]{if(resample(y,out,48000,w)!=Status::Ok)std::abort();});
 }
 Buffer x{a.data(),a.size(),a.size(),48000};
 bench("PCM16",[&]{if(float_to_pcm16(x,pcm.data(),pcm.size(),.3f)!=Status::Ok)std::abort();},31);
 std::vector<float> z(8192*2),roots(8192);fft::Plan f{8192,roots.data()};f.prepare();
 for(size_t i=0;i<z.size();++i)z[i]=.01f*std::sin(.22f*i);
 bench("FFT 8192 roundtrip x 100",[&]{for(int i=0;i<100;++i){if(f.transform(z.data(),false)!=Status::Ok||f.transform(z.data(),true)!=Status::Ok)std::abort();}},9);
 std::vector<float> dry(24000*8),work(24000*16);for(size_t i=0;i<dry.size();++i)dry[i]=.2f*std::sin(.03f*i);
 Effect e{Kind::Echo,240,.5f};Buffer s{work.data(),0,work.size(),24000};
 bench("Echo 24k 8s",[&]{std::copy(dry.begin(),dry.end(),b.begin());Buffer v{b.data(),dry.size(),b.size(),24000};if(process(v,s,&e,1)!=Status::Ok)std::abort();});
}

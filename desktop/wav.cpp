#include "wav.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <fstream>
#include <limits>
#include <stdexcept>

namespace slavebeast::desktop {
namespace {
uint16_t u16(const unsigned char* p){return uint16_t(p[0])|(uint16_t(p[1])<<8);}
uint32_t u32(const unsigned char* p){return uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);}
void get(std::istream& s,void* p,std::size_t n){if(n&&!s.read(static_cast<char*>(p),static_cast<std::streamsize>(n)))throw std::runtime_error("Truncated WAV");}
void seek(std::istream& s,uint64_t p){s.seekg(static_cast<std::streamoff>(p));if(!s)throw std::runtime_error("Invalid WAV offset");}
void put16(std::ostream& s,uint16_t n){const unsigned char p[]={static_cast<unsigned char>(n),static_cast<unsigned char>(n>>8)};s.write(reinterpret_cast<const char*>(p),2);}
void put32(std::ostream& s,uint32_t n){put16(s,static_cast<uint16_t>(n));put16(s,static_cast<uint16_t>(n>>16));}
bool tag(const unsigned char* p,const char* t){return std::memcmp(p,t,4)==0;}
float decode(const unsigned char* p,unsigned bits,bool floating){
    if(floating){const uint32_t raw=u32(p);float v;static_assert(sizeof(v)==4&&std::numeric_limits<float>::is_iec559);std::memcpy(&v,&raw,4);if(!std::isfinite(v))throw std::runtime_error("Non-finite float sample");return v;}
    if(bits==8)return (static_cast<int>(p[0])-128)/128.f;
    if(bits==16){const auto n=u16(p);return (n>=32768?static_cast<int32_t>(n)-65536:static_cast<int32_t>(n))/32768.f;}
    if(bits==24){const uint32_t n=uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16);return (n>=0x800000?static_cast<int32_t>(n)-0x1000000:static_cast<int32_t>(n))/8388608.f;}
    const uint32_t n=u32(p);const int64_t signed_value=n>=0x80000000u?static_cast<int64_t>(n)-0x100000000LL:n;
    return static_cast<float>(signed_value/2147483648.0);
}
}
Audio read_wav(const std::filesystem::path& path,double max_seconds){
    if(!std::isfinite(max_seconds)||max_seconds<=0||max_seconds>60)throw std::runtime_error("Invalid import limit");
    std::ifstream s(path,std::ios::binary);if(!s)throw std::runtime_error("Cannot open input WAV");
    s.seekg(0,std::ios::end);const auto physical=s.tellg();if(physical<12)throw std::runtime_error("Not a RIFF WAV");
    seek(s,0);std::array<unsigned char,12> header{};get(s,header.data(),12);
    if(!tag(header.data(),"RIFF")||!tag(header.data()+8,"WAVE"))throw std::runtime_error("Only little-endian RIFF/WAVE supported");
    const uint64_t end=uint64_t(u32(header.data()+4))+8;
    if(end<12||end>static_cast<uint64_t>(physical))throw std::runtime_error("Invalid RIFF length");
    std::array<unsigned char,64> fmt{};uint32_t fmt_size=0,data_size=0;uint64_t data_pos=0;
    for(uint64_t pos=12;pos+8<=end;){
        seek(s,pos);std::array<unsigned char,8> ch{};get(s,ch.data(),8);
        const uint32_t size=u32(ch.data()+4);const uint64_t start=pos+8,next=start+size+(size&1u);
        if(next>end)throw std::runtime_error("Truncated WAV chunk");
        if(tag(ch.data(),"fmt ")){
            if(fmt_size||size<16)throw std::runtime_error("Missing or duplicate format");
            fmt_size=size;get(s,fmt.data(),std::min<std::size_t>(size,fmt.size()));
        }else if(tag(ch.data(),"data")){
            if(data_pos)throw std::runtime_error("Multiple data chunks unsupported");
            data_pos=start;data_size=size;
        }
        pos=next;
    }
    if(!fmt_size||!data_pos)throw std::runtime_error("Missing format or data chunk");
    unsigned format=u16(fmt.data()),channels=u16(fmt.data()+2),rate=u32(fmt.data()+4),bits=u16(fmt.data()+14);
    const unsigned align=u16(fmt.data()+12),byte_rate=u32(fmt.data()+8);
    if(format==0xfffe){
        // WAVE_FORMAT_EXTENSIBLE standard PCM or IEEE float GUID.
        const unsigned char suffix[]={0x00,0x00,0x00,0x00,0x10,0x00,0x80,0x00,0x00,0xaa,0x00,0x38,0x9b,0x71};
        if(fmt_size<40||u16(fmt.data()+16)<22||u16(fmt.data()+16)>fmt_size-18||std::memcmp(fmt.data()+26,suffix,sizeof(suffix))!=0)throw std::runtime_error("Unsupported extensible WAV subtype");
        const auto valid=u16(fmt.data()+18);
        if(!valid||valid>bits)throw std::runtime_error("Invalid valid-bit count");
        format=u16(fmt.data()+24);
        if(format==3&&valid!=32)throw std::runtime_error("Unsupported extensible float width");
    }
    const bool floating=format==3;
    if((format!=1&&format!=3)||(floating?bits!=32:(bits!=8&&bits!=16&&bits!=24&&bits!=32))||channels<1||channels>2||rate<8000||rate>192000)
        throw std::runtime_error("Unsupported format: need mono/stereo PCM8/16/24/32 or float32, 8–192 kHz");
    const auto sample_bytes=bits/8;
    if(align!=channels*sample_bytes||byte_rate!=rate*align||data_size%align)throw std::runtime_error("Invalid WAV frame layout");
    const std::size_t frames=data_size/align;
    if(frames>60u*48000u||frames>static_cast<std::size_t>(std::floor(max_seconds*rate)))throw std::runtime_error("Input exceeds recording duration limit");
    Audio audio{rate,channels,bits,floating,std::vector<float>(frames)};
    seek(s,data_pos);
    std::array<unsigned char,8192> block{};
    const std::size_t batch=block.size()/align;
    for(std::size_t i=0;i<frames;){
        const auto n=std::min(batch,frames-i);get(s,block.data(),n*align);
        for(std::size_t j=0;j<n;++j){
            const auto* p=block.data()+j*align;
            // Avoid overflow for large but finite float samples.
            float a=decode(p,bits,floating);
            if(channels==2)a=0.5f*a+0.5f*decode(p+sample_bytes,bits,floating);
            audio.mono[i+j]=a;
        }
        i+=n;
    }
    return audio;
}
void write_pcm16(const std::filesystem::path& path,unsigned rate,const std::vector<int16_t>& data){
    if(rate<8000||rate>48000||data.size()>(UINT32_MAX-36u)/2u)throw std::runtime_error("Invalid output WAV format");
    std::ofstream s(path,std::ios::binary|std::ios::trunc);if(!s)throw std::runtime_error("Cannot create output WAV");
    const auto bytes=static_cast<uint32_t>(data.size()*2);
    s.write("RIFF",4);put32(s,36+bytes);s.write("WAVEfmt ",8);put32(s,16);put16(s,1);put16(s,1);
    put32(s,rate);put32(s,rate*2);put16(s,2);put16(s,16);s.write("data",4);put32(s,bytes);
    for(const auto sample:data)put16(s,static_cast<uint16_t>(sample));
    s.flush();if(!s)throw std::runtime_error("WAV write failed");
}
}

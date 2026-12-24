#include "../dsp/engine.hpp"
#include "wav.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace soundbox;
namespace fs=std::filesystem;
namespace {
using Clock=std::chrono::steady_clock;
uint64_t clock_us(void*) {return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(Clock::now().time_since_epoch()).count());}
double elapsed(uint64_t a){return (clock_us(nullptr)-a)/1000.0;}
struct Settings {
    unsigned rate=24000,outRate=48000;
    double maxInput=8,maxOutput=16;
    float ceiling=0.3f;
    bool inputRms=false,outputRms=false;float inputRmsDb=-24,outputRmsDb=-24;
    bool trim=true,overwrite=false;
    TrimConfig trimConfig{};
    TailConfig tail{};
    std::string input,output,metrics,dry;
    std::vector<Effect> chain;
    std::vector<std::vector<ModLane>> lanes;
};
const char* status(Status s){
    switch(s){case Status::Ok:return "OK";case Status::Invalid:return "invalid parameter or buffer";case Status::CapacityExceeded:return "capacity exceeded";case Status::Cancelled:return "cancelled";case Status::NonFinite:return "non-finite sample";}return "unknown";
}
void checked(Status s,const char* stage){if(s!=Status::Ok)throw std::runtime_error(std::string(stage)+": "+status(s));}
double number(const std::string& str){
    std::istringstream input(str);input.imbue(std::locale::classic());double v=0;
    if(!(input>>v)||!std::isfinite(v))throw std::runtime_error("Invalid number: "+str);
    input>>std::ws;if(!input.eof())throw std::runtime_error("Invalid number: "+str);return v;
}
float decimal(const std::string& s){
    const auto v=number(s);
    if(std::abs(v)>std::numeric_limits<float>::max())throw std::runtime_error("Number outside float range");
    return static_cast<float>(v);
}
unsigned sample_rate_arg(const std::string& s){
    const auto v=number(s);
    if(v<0||v>48000||std::floor(v)!=v||!supported_rate(static_cast<unsigned>(v)))throw std::runtime_error("Unsupported processing/output rate");
    return static_cast<unsigned>(v);
}
Effect effect(const std::string& spec){
    const auto colon=spec.find(':');auto id=spec.substr(0,colon);const bool bypass=!id.empty()&&id[0]=='!';
    if(bypass)id.erase(0,1);
    std::size_t n=0;const auto* ds=descriptors(n);
    const Descriptor* d=nullptr;
    for(std::size_t j=0;j<n;++j)if(id==ds[j].id){d=&ds[j];break;}
    if(!d)throw std::runtime_error("Unknown module: "+id);
    float p[max_parameters]{};bool already[max_parameters]{};float wetMix=100;bool mixSeen=false;
    for(unsigned j=0;j<d->parameterCount;++j)p[j]=d->parameters[j].initial;
    if(colon!=std::string::npos){
        std::size_t start=colon+1;
        if(start>=spec.size())throw std::runtime_error("Missing parameters after colon");
        while(start<spec.size()){
            const auto comma=spec.find(',',start);const auto param=spec.substr(start,comma==std::string::npos?comma:comma-start);const auto equals=param.find('=');
            if(equals==std::string::npos||equals==0||equals==param.size()-1)throw std::runtime_error("Expected parameter=value: "+param);
            const auto key=param.substr(0,equals);
            if(key=="wetMix"){
                if(mixSeen)throw std::runtime_error("Duplicate wetMix");
                wetMix=decimal(param.substr(equals+1));mixSeen=true;
                if(wetMix<0||wetMix>100)throw std::runtime_error("Invalid wetMix (0..100)");
            }else{
            unsigned j=0;for(;j<d->parameterCount;++j)if(key==d->parameters[j].id)break;
            if(j==d->parameterCount||already[j])throw std::runtime_error("Unknown or duplicate parameter "+id+"."+key);
            already[j]=true;p[j]=decimal(param.substr(equals+1));
            }
            if(comma==std::string::npos)break;
            start=comma+1;if(start==spec.size())throw std::runtime_error("Trailing comma in parameter list");
        }
    }
    Effect e{d->kind,p[0],p[1],p[2],bypass};for(unsigned j=3;j<d->parameterCount;++j)e.parameter(j)=p[j];e.wetMix=wetMix;return e;
}
std::vector<std::string> split(const std::string& str,char separator){
    std::vector<std::string> fields;std::size_t start=0;
    for(;;){const auto end=str.find(separator,start);fields.push_back(str.substr(start,end==std::string::npos?end:end-start));
        if(end==std::string::npos)return fields;
        start=end+1;
    }
}
ModLane modulation(Kind kind,const std::string& spec){
    // param,source,from,to,frequencyHz,seed,attackMs,releaseMs,sensitivity,curve,points
    const auto f=split(spec,',');
    if(f.size()!=11)throw std::runtime_error("Expected 11 modulation fields; see --help");
    std::size_t n=0;const auto* ds=descriptors(n);
    const Descriptor* d=nullptr;
    for(std::size_t i=0;i<n;++i)if(ds[i].kind==kind){d=&ds[i];break;}
    if(!d)throw std::runtime_error("Unknown modulation module");
    ModLane m{};
    while(m.parameter<d->parameterCount&&f[0]!=d->parameters[m.parameter].id)++m.parameter;
    if(!modulatable(kind,m.parameter))throw std::runtime_error("Parameter does not support modulation: "+f[0]);
    const std::string sources[]={"envelope","sine","triangle","saw","square","randomHold","randomSmooth","follower"};
    unsigned j=0;for(;j<8&&f[1]!=sources[j];++j){}
    if(j==8)throw std::runtime_error("Unknown modulation source");
    m.source=static_cast<ModSource>(j);
    m.from=decimal(f[2]);m.to=decimal(f[3]);m.frequencyHz=decimal(f[4]);
    const auto seed=number(f[5]);if(seed<1||seed>65535||std::floor(seed)!=seed)throw std::runtime_error("Invalid modulation seed");
    m.seed=static_cast<uint32_t>(seed);m.attackMs=decimal(f[6]);m.releaseMs=decimal(f[7]);m.sensitivity=decimal(f[8]);
    const std::string curves[]={"linear","smooth","exponential"};
    for(j=0;j<3&&f[9]!=curves[j];++j){}
    if(j==3)throw std::runtime_error("Unknown envelope curve");
    m.curve=static_cast<ModCurve>(j);
    if(!f[10].empty()){
        for(const auto& point:split(f[10],';')){
            const auto v=split(point,'=');
            if(v.size()!=2||m.pointCount==max_mod_points)throw std::runtime_error("Invalid modulation points");
            m.points[m.pointCount++]={decimal(v[0]),decimal(v[1])};
        }
    }
    return m;
}
void help(){
    std::cout<<"SLAVE BEAST desktop render 0.12\n"
      <<"  slave-beast-render INPUT.wav OUTPUT.wav [options]\n"
      <<"  --rate N           processing rate (default 24000)\n"
      <<"  --output-rate N    output WAV rate (default 48000)\n"
      <<"  --fx ID[:key=value,key=value]  repeat in order; !ID bypasses; wetMix=0..100\n"
      <<"  --input-rms-db N  gated RMS target after trim (-40..-10 dBFS)\n"
      <<"  --output-rms-db N gated RMS target before output peak ceiling\n"
      <<"  --mod PARAM,SOURCE,FROM,TO,Hz,seed,attackMs,releaseMs,sensitivity,curve,points  attach to last --fx; points t=v;t=v (0..1)\n"
      <<"  --mod-file FILE    lines NODE_INDEX|modulation-spec (after all --fx)\n"
      <<"  --no-trim          skip automatic trim\n"
      <<"  --trim-threshold R minimum linear RMS (default 0.001)\n"
      <<"  --max-input S      import duration limit (default 8 s)\n"
      <<"  --max-output S     render duration limit (default 16 s)\n"
      <<"  --ceiling R        final digital peak (default 0.3; not an SPL limit)\n"
      <<"  --tail-ms N       shared effect decay window (default 1000; 0 disables)\n"
      <<"  --tail-fade-ms N  final linear fade (default 100)\n"
      <<"  --dry FILE         limited pre-effect audition WAV + waveform metrics\n"
      <<"  --metrics FILE     write JSON timings/metadata, host only\n"
      <<"  --overwrite        permit existing output/metrics files (never input)\n"
      <<"  --list-json        module descriptors for host UI\n"
      <<"  --help             show help\n";
}
void catalog(){
    std::size_t n=0;const auto* ds=descriptors(n);
    std::cout<<"{\"version\":\"0.12\",\"preview\":true,\"effectTail\":true,\"sampleEdit\":true,\"expandedDsp\":true,\"granular\":true,\"automation\":true,\"spectral\":true,\"timePitch\":true,\"eventSlicing\":true,\"nodeMix\":true,\"rmsTargets\":true,\"rates\":[8000,12000,16000,24000,32000,48000],\"modules\":[";
    for(std::size_t j=0;j<n;++j){
        const auto& d=ds[j];if(j)std::cout<<',';
        std::cout<<"{\"id\":\""<<d.id<<"\",\"category\":\""<<d.category<<"\",\"version\":"<<d.version
                 <<",\"changesLength\":"<<(d.changesLength?"true":"false")<<",\"wholeBuffer\":"<<(d.wholeBuffer?"true":"false")<<",\"parameters\":[";
        for(unsigned i=0;i<d.parameterCount;++i){
            const auto& p=d.parameters[i];if(i)std::cout<<',';
            std::cout<<"{\"id\":\""<<p.id<<"\",\"unit\":\""<<p.unit<<"\",\"min\":"<<p.minimum<<",\"max\":"<<p.maximum
                     <<",\"default\":"<<p.initial<<",\"nyquistBound\":"<<(p.nyquistBound?"true":"false")<<",\"integer\":"<<(p.integer?"true":"false")<<",\"modulatable\":"<<(modulatable(d.kind,i)?"true":"false")<<'}';
        }
        std::cout<<"]}";
    }
    std::cout<<"]}\n";
}
Settings parse(const std::vector<std::string>& argv){
    if(argv.size()<3)throw std::runtime_error("Specify input and output WAV (see --help)");
    Settings c;c.input=argv[1];c.output=argv[2];
    for(std::size_t i=3;i<argv.size();++i){
        std::string opt=argv[i];
        const auto value=[&](){if(i+1==argv.size())throw std::runtime_error("Missing value for "+opt);return argv[++i];};
        if(opt=="--rate")c.rate=sample_rate_arg(value());
        else if(opt=="--output-rate")c.outRate=sample_rate_arg(value());
        else if(opt=="--fx"){if(c.chain.size()==max_chain_nodes)throw std::runtime_error("Too many modules");c.chain.push_back(effect(value()));c.lanes.emplace_back();}
        else if(opt=="--mod"){
            if(c.chain.empty())throw std::runtime_error("--mod needs a preceding --fx");
            auto& lane=c.lanes.back();if(lane.size()>=max_parameters)throw std::runtime_error("Too many modulation lanes");
            auto m=modulation(c.chain.back().kind,value());
            for(const auto& old:lane)if(old.parameter==m.parameter)throw std::runtime_error("Duplicate modulation target");
            lane.push_back(m);
        }
        else if(opt=="--mod-file"){
            std::ifstream in(fs::u8path(value()));
            if(!in)throw std::runtime_error("Cannot open modulation file");
            std::string line;
            while(std::getline(in,line)){
                if(!line.empty()&&line.back()=='\r')line.pop_back();
                if(line.size()>2048)throw std::runtime_error("Modulation file line too long");
                const auto sep=line.find('|');
                if(sep==std::string::npos)throw std::runtime_error("Invalid modulation file line");
                const auto v=number(line.substr(0,sep));
                if(v<0||v>=c.chain.size()||std::floor(v)!=v)throw std::runtime_error("Invalid modulation node index");
                const auto idx=static_cast<std::size_t>(v);
                auto& lanes=c.lanes[idx];
                if(lanes.size()>=max_parameters)throw std::runtime_error("Too many modulation lanes");
                auto m=modulation(c.chain[idx].kind,line.substr(sep+1));
                for(const auto& old:lanes)if(old.parameter==m.parameter)throw std::runtime_error("Duplicate modulation target");
                lanes.push_back(m);
            }
            if(in.bad())throw std::runtime_error("Cannot read modulation file");
        }
        else if(opt=="--no-trim")c.trim=false;
        else if(opt=="--trim-threshold")c.trimConfig.minRms=decimal(value());
        else if(opt=="--max-input")c.maxInput=number(value());
        else if(opt=="--max-output")c.maxOutput=number(value());
        else if(opt=="--ceiling")c.ceiling=decimal(value());
        else if(opt=="--input-rms-db"){c.inputRms=true;c.inputRmsDb=decimal(value());}
        else if(opt=="--output-rms-db"){c.outputRms=true;c.outputRmsDb=decimal(value());}
        else if(opt=="--metrics")c.metrics=value();
        else if(opt=="--dry")c.dry=value();
        else if(opt=="--tail-ms")c.tail.durationMs=decimal(value());
        else if(opt=="--tail-fade-ms")c.tail.fadeMs=decimal(value());
        else if(opt=="--overwrite")c.overwrite=true;
        else throw std::runtime_error("Unknown option: "+opt);
    }
    if(c.maxInput<=0||c.maxInput>60||c.maxOutput<=0||c.maxOutput>60||c.ceiling<0||c.ceiling>1||c.trimConfig.minRms<0||c.trimConfig.minRms>1)
        throw std::runtime_error("Invalid limit or threshold");
    if((c.inputRms&&(c.inputRmsDb<-40||c.inputRmsDb>-10))||(c.outputRms&&(c.outputRmsDb<-40||c.outputRmsDb>-10)))
        throw std::runtime_error("Invalid RMS target (-40..-10 dBFS)");
    // Attach only after all vectors are built. Returning Settings by move
    // transfers the allocations intact; settings remain alive through render.
    for(std::size_t i=0;i<c.chain.size();++i){
        c.chain[i].modulation=c.lanes[i].data();
        c.chain[i].modulationCount=static_cast<unsigned>(c.lanes[i].size());
    }
    return c;
}
bool same_path(const fs::path& a,const fs::path& b){
    if(fs::absolute(a).lexically_normal()==fs::absolute(b).lexically_normal())return true;
    return fs::exists(a)&&fs::exists(b)&&fs::equivalent(a,b);
}
using Envelope=std::vector<std::array<float,2>>;
Envelope envelope(const float* data,std::size_t n){
    const auto bins=std::min<std::size_t>(640,n);Envelope result;result.reserve(bins);
    for(std::size_t i=0;i<bins;++i){
        const auto first=i*n/bins,last=(i+1)*n/bins;
        const auto mm=std::minmax_element(data+first,data+last);
        result.push_back({*mm.first,*mm.second});
    }
    return result;
}
void envelope_json(std::ostream& out,const Envelope& e){
    out<<"[";bool first=true;for(const auto& v:e){if(!first)out<<",";first=false;out<<"["<<v[0]<<","<<v[1]<<"]";}out<<"]";
}
struct Metrics {
    unsigned sourceRate=0,sourceChannels=0;
    std::size_t sourceSamples=0,preparedSamples=0,trimFirst=0,trimLast=0,trimmedSamples=0,renderedSamples=0,outputSamples=0;
    double importMs=0,inputSrcMs=0,trimMs=0,dspMs=0,outputSrcMs=0,pcmMs=0,exportMs=0,totalMs=0;
    float trimThreshold=0,peakBeforeLimit=0,peakAfterLimit=0;
    float inputRmsGain=1,outputRmsGain=1;double levelMs=0;
    std::vector<NodeMetrics> nodes;
    std::vector<std::vector<uint32_t>> eventMaps;
    Envelope inputEnvelope,outputEnvelope;
    double previewMs=0;
    std::size_t drySamples=0;
    TailResult tail{};
    std::size_t audioCapacitySamples=0,scratchCapacitySamples=0;
};
void on_node(void* p,const NodeMetrics& m){
    // reserve max chain size before calling process, so callback does not allocate.
    static_cast<Metrics*>(p)->nodes.push_back(m);
}
void on_event_map(void* p,std::size_t index,const float* cuts,unsigned count){
    // Each event node's map storage is reserved before process().
    auto& dst=static_cast<Metrics*>(p)->eventMaps[index];
    dst.clear();for(unsigned k=0;k<count;++k)dst.push_back(static_cast<uint32_t>(cuts[k]));
}
std::size_t count_at(std::size_t n,unsigned source,unsigned dest){
    return static_cast<std::size_t>((static_cast<uint64_t>(n)*dest+source-1)/source);
}
float peak(const Buffer& b){float p=0;for(std::size_t i=0;i<b.count;++i)p=std::max(p,std::abs(b.data[i]));return p;}
void metrics_json(std::ostream& out,const Settings& c,const Metrics& m){
    out.imbue(std::locale::classic());out<<std::setprecision(9)
       <<"{\n  \"version\": \"0.12\",\n  \"platform\": \"host\",\n  \"deviceBenchmark\": false,\n"
       <<"  \"sourceRate\": "<<m.sourceRate<<",\n  \"sourceChannels\": "<<m.sourceChannels<<",\n  \"sourceSamples\": "<<m.sourceSamples
       <<",\n  \"processingRate\": "<<c.rate<<",\n  \"outputRate\": "<<c.outRate<<",\n  \"preparedSamples\": "<<m.preparedSamples
       <<",\n  \"trimFirst\": "<<m.trimFirst<<",\n  \"trimLast\": "<<m.trimLast<<",\n  \"trimmedSamples\": "<<m.trimmedSamples
       <<",\n  \"trimThreshold\": "<<m.trimThreshold<<",\n  \"renderedSamples\": "<<m.renderedSamples<<",\n  \"outputSamples\": "<<m.outputSamples
       <<",\n  \"audioCapacitySamples\": "<<m.audioCapacitySamples<<",\n  \"scratchCapacitySamples\": "<<m.scratchCapacitySamples
       <<",\n  \"tailRequestedSamples\": "<<m.tail.requestedSamples<<",\n  \"tailSamples\": "<<m.tail.paddedSamples<<",\n  \"tailFadeSamples\": "<<m.tail.fadeSamples
       <<",\n  \"inputRmsEnabled\": "<<(c.inputRms?"true":"false")<<",\n  \"outputRmsEnabled\": "<<(c.outputRms?"true":"false")
       <<",\n  \"inputRmsGain\": "<<m.inputRmsGain<<",\n  \"outputRmsGain\": "<<m.outputRmsGain
       <<",\n  \"levelMs\": "<<m.levelMs
       <<",\n  \"peakBeforeLimit\": "<<m.peakBeforeLimit<<",\n  \"peakAfterLimit\": "<<m.peakAfterLimit
       <<",\n  \"timingMs\": {\"import\":"<<m.importMs<<",\"inputSrc\":"<<m.inputSrcMs<<",\"trim\":"<<m.trimMs<<",\"dsp\":"<<m.dspMs
       <<",\"outputSrc\":"<<m.outputSrcMs<<",\"pcm\":"<<m.pcmMs<<",\"export\":"<<m.exportMs<<",\"total\":"<<m.totalMs<<"},\n  \"nodes\": [";
    bool first=true;for(const auto& n:m.nodes){
        if(!first)out<<',';
        first=false;
        out<<"{\"index\":"<<n.index<<",\"id\":\""<<name(n.kind)<<"\",\"inputSamples\":"<<n.inputSamples
           <<",\"wetMix\":"<<c.chain[n.index].wetMix<<",\"blendSamples\":"<<n.blendSamples
           <<",\"outputSamples\":"<<n.outputSamples<<",\"elapsedMs\":"<<n.elapsedUs/1000.0<<",\"scratchSamples\":"<<n.scratchSamples<<",\"modulationLanes\":"<<c.chain[n.index].modulationCount<<",\"fftSize\":"<<n.fftSize<<",\"fftForwardFrames\":"<<n.fftForwardFrames<<",\"fftInverseFrames\":"<<n.fftInverseFrames<<",\"wsolaFrames\":"<<n.wsolaFrames<<",\"wsolaComparisons\":"<<n.wsolaComparisons<<",\"wsolaFilterTaps\":"<<n.wsolaFilterTaps
           <<",\"eventSlices\":"<<n.eventSlices<<",\"eventAnalysisSamples\":"<<n.eventAnalysisSamples<<",\"eventJoins\":"<<n.eventJoins<<",\"vocoderBands\":"<<(n.kind==Kind::Vocoder?c.chain[n.index].a:0)<<",\"eventBoundaries\":[";
        bool firstCut=true;for(auto cut:m.eventMaps[n.index]){if(!firstCut)out<<',';firstCut=false;out<<cut;}
        out<<"]}";
    }
    out<<"]";
    if(!c.dry.empty()){
        out<<",\n  \"previewMs\": "<<m.previewMs<<",\n  \"drySamples\": "<<m.drySamples<<",\n  \"inputEnvelope\": ";
        envelope_json(out,m.inputEnvelope);out<<",\n  \"outputEnvelope\": ";envelope_json(out,m.outputEnvelope);
    }
    out<<"\n}\n";
}
int render(const Settings& c){
    const auto inpath=fs::u8path(c.input),outpath=fs::u8path(c.output),metricpath=fs::u8path(c.metrics),drypath=fs::u8path(c.dry);
    if(same_path(inpath,outpath)||(!c.metrics.empty()&&(same_path(inpath,metricpath)||same_path(outpath,metricpath))))throw std::runtime_error("Input, output and metrics must be different files");
    if(!c.dry.empty()&&(same_path(inpath,drypath)||same_path(outpath,drypath)||(!c.metrics.empty()&&same_path(metricpath,drypath))))throw std::runtime_error("Preview and other files must be different files");
    if(!c.overwrite&&!c.dry.empty()&&fs::exists(drypath))throw std::runtime_error("Dry output exists");
    if(!c.overwrite&&(fs::exists(outpath)||(!c.metrics.empty()&&fs::exists(metricpath))))throw std::runtime_error("Output exists; choose a different path or use --overwrite");
    Metrics m;m.nodes.reserve(c.chain.size());m.eventMaps.resize(c.chain.size());
    for(std::size_t i=0;i<c.chain.size();++i){
        const auto k=c.chain[i].kind;
        if(k==Kind::EventShuffle||k==Kind::EventRepeat||k==Kind::EventStutter||k==Kind::EventReverse)
            m.eventMaps[i].reserve(max_event_slices+1);
    }
    const auto total_start=clock_us(nullptr);auto start=clock_us(nullptr);
    auto source=slavebeast::desktop::read_wav(inpath,c.maxInput);
    m.importMs=elapsed(start);m.sourceRate=source.rate;m.sourceChannels=source.channels;m.sourceSamples=source.mono.size();
    if(!c.dry.empty()){start=clock_us(nullptr);m.inputEnvelope=envelope(source.mono.data(),source.mono.size());m.previewMs+=elapsed(start);}
    const auto cap=static_cast<std::size_t>(std::floor(c.maxOutput*c.rate));
    if(!cap)throw std::runtime_error("Output limit too short");
    const auto sourceAt48=source.rate>48000?count_at(source.mono.size(),source.rate,48000):source.mono.size();
    const auto prepared=count_at(sourceAt48,source.rate>48000?48000:source.rate,c.rate);
    if(prepared>cap)throw std::runtime_error("Input SRC: capacity exceeded");
    std::vector<float> audio(std::max<std::size_t>(1,prepared));
    Buffer working{audio.data(),0,audio.size(),c.rate};
    auto kernel=std::make_unique<ResamplerWorkspace>();start=clock_us(nullptr);
    if(!source.mono.empty()){
        // First stage for higher-rate imports avoids an excessive single conversion ratio.
        if(source.rate>48000){
            std::vector<float> stage(count_at(source.mono.size(),source.rate,48000));
            Buffer from{source.mono.data(),source.mono.size(),source.mono.size(),source.rate},to{stage.data(),0,stage.size(),48000};
            checked(resample(from,to,48000,*kernel),"High-rate import SRC");
            source.mono=std::move(stage);source.rate=48000;
        }
        Buffer from{source.mono.data(),source.mono.size(),source.mono.size(),source.rate};
        checked(resample(from,working,c.rate,*kernel),"Input SRC");
    }
    std::vector<float>().swap(source.mono);
    m.inputSrcMs=elapsed(start);m.preparedSamples=working.count;start=clock_us(nullptr);
    TrimResult tr{};tr.last=working.count;
    if(c.trim)checked(trim(working,c.trimConfig,tr),"Trim");
    m.trimMs=elapsed(start);m.trimFirst=tr.first;m.trimLast=tr.last;m.trimThreshold=tr.threshold;m.trimmedSamples=working.count;
    if(c.inputRms){
        start=clock_us(nullptr);checked(normalize_rms(working,c.inputRmsDb,1.f,m.inputRmsGain),"Input RMS");m.levelMs+=elapsed(start);
    }
    ChainPlan planned{};
    checked(plan_chain(working.count,cap,c.rate,c.chain.data(),c.chain.size(),planned,{},c.tail),"DSP plan");
    if(planned.peakSamples>audio.size()){
        std::vector<float> larger(planned.peakSamples);
        std::copy_n(audio.data(),working.count,larger.data());
        audio.swap(larger);
    }
    working.data=audio.data();working.capacity=audio.size();
    m.audioCapacitySamples=audio.size();
    m.scratchCapacitySamples=planned.scratchSamples;
    std::vector<float> scratch(planned.scratchSamples);
    Buffer work{scratch.data(),0,scratch.size(),c.rate};
    std::vector<int16_t> dryPcm;
    if(!c.dry.empty()){
        start=clock_us(nullptr);
        const auto dry_n=count_at(working.count,c.rate,c.outRate);
        if(dry_n>static_cast<std::size_t>(std::floor(c.maxOutput*c.outRate)))throw std::runtime_error("Dry output duration exceeded");
        std::vector<float> dryAudio(std::max<std::size_t>(1,dry_n));
        Buffer dry{dryAudio.data(),0,dryAudio.size(),c.outRate};
        checked(resample(working,dry,c.outRate,*kernel),"Dry preview SRC");
        peak_limit(dry,c.ceiling);dryPcm.resize(dry.count);
        checked(float_to_pcm16(dry,dryPcm.data(),dryPcm.size(),c.ceiling),"Dry preview PCM");
        m.drySamples=dry.count;m.previewMs+=elapsed(start);
    }
    start=clock_us(nullptr);
    Hooks hooks{&m,nullptr,clock_us,on_node,on_event_map};
    checked(process(working,work,c.chain.data(),c.chain.size(),hooks,c.tail,&m.tail),"DSP");
    std::vector<float>().swap(scratch);
    m.dspMs=elapsed(start);m.renderedSamples=working.count;start=clock_us(nullptr);
    const auto output_n=count_at(working.count,c.rate,c.outRate);
    if(output_n>static_cast<std::size_t>(std::floor(c.maxOutput*c.outRate)))throw std::runtime_error("Output duration exceeded");
    std::vector<float> output;
    if(c.rate==c.outRate){
        // No SRC required, transfer ownership rather than copy a full take.
        output=std::move(audio);
    }else{
        output.resize(std::max<std::size_t>(1,output_n));
        Buffer dest{output.data(),0,output.size(),c.outRate};
        checked(resample(working,dest,c.outRate,*kernel),"Output SRC");
        std::vector<float>().swap(audio);
    }
    Buffer rendered{output.data(),output_n,output.size(),c.outRate};
    m.outputSrcMs=elapsed(start);
    start=clock_us(nullptr);m.outputSamples=rendered.count;
    if(c.outputRms){
        checked(normalize_rms(rendered,c.outputRmsDb,c.ceiling,m.outputRmsGain),"Output RMS");m.levelMs+=elapsed(start);start=clock_us(nullptr);
    }
    m.peakBeforeLimit=peak(rendered);peak_limit(rendered,c.ceiling);m.peakAfterLimit=peak(rendered);
    std::vector<int16_t> pcm(rendered.count);checked(float_to_pcm16(rendered,pcm.data(),pcm.size(),c.ceiling),"PCM");
    m.pcmMs=elapsed(start);start=clock_us(nullptr);
    slavebeast::desktop::write_pcm16(outpath,c.outRate,pcm);m.exportMs=elapsed(start);
    if(!c.dry.empty()){
        start=clock_us(nullptr);
        m.outputEnvelope=envelope(rendered.data,rendered.count);
        slavebeast::desktop::write_pcm16(drypath,c.outRate,dryPcm);
        m.previewMs+=elapsed(start);
    }
    m.totalMs=elapsed(total_start);
    if(!c.metrics.empty()){
        std::ofstream out(metricpath);if(!out)throw std::runtime_error("Cannot write metrics file");metrics_json(out,c,m);out.flush();if(!out)throw std::runtime_error("Failed writing metrics");
    }
    metrics_json(std::cout,c,m);
    return 0;
}
int run(const std::vector<std::string>& argv){
    try{
        std::cout.imbue(std::locale::classic());
        if(argv.size()==2&&(argv[1]=="--help"||argv[1]=="-h")){help();return 0;}
        if(argv.size()==2&&argv[1]=="--list-json"){catalog();return 0;}
        return render(parse(argv));
    }catch(const std::exception& e){std::cerr<<"SLAVE BEAST: "<<e.what()<<'\n';return 1;}
}
}
#ifdef _WIN32
int wmain(int argc,wchar_t** argv){
    std::vector<std::string> args;for(int i=0;i<argc;++i)args.push_back(fs::path(argv[i]).u8string());return run(args);
}
#else
int main(int argc,char** argv){
    return run(std::vector<std::string>(argv,argv+argc));
}
#endif


#pragma once
#include <cstddef>
#include <cstdint>

namespace soundbox {
constexpr unsigned sample_rate = 48000; // default I/O rate, not the processing rate
constexpr unsigned max_rate = 48000;
constexpr std::size_t max_buffer_samples = 60u * max_rate;
constexpr std::size_t max_chain_nodes = 64;
constexpr unsigned max_event_slices = 256;
constexpr float max_samples_peak = 1.0f;

enum class Kind { Gain, Reverse, Ring, Echo, Rate, Crop, Lowpass, Highpass, Allpass, PeakEq, WaveShape, Normalize, Repeat, Stutter, Slice, Shuffle, PingPong, HardClip, Bitcrusher, RateReduce, Wavefolder, Rectifier, Slew,
    Chebyshev, Bias, Bandpass, Notch, LowShelf, HighShelf, DCBlock, Tremolo,
    Chorus, Vibrato, Flanger, Phaser, Comb, Diffusion, Reverb, Gate, Compressor, Limiter, Transient, Fade, TimeStretch, PitchShift, GrainCloud, GrainFreeze, PaulStretch, SpectralFreeze, SpectralSmear, FormantShift, Wsola, PhaseVocoder, EventShuffle, EventRepeat, EventStutter, EventReverse, Vocoder };
// Caller-owned, optional lanes; no allocations or per-effect lane storage when static.
// Absolute output range in native parameter units (from/to may be inverted).
enum class ModSource { Envelope, Sine, Triangle, Saw, Square, RandomHold, RandomSmooth, Follower };
enum class ModCurve { Linear, Smooth, Exponential };
constexpr unsigned max_mod_points=16;
constexpr unsigned max_parameters=11;
struct ModPoint { float time=0, value=0; }; // normalized time and source value
struct ModLane {
    unsigned parameter=0;
    ModSource source=ModSource::Envelope;
    float from=0,to=1,frequencyHz=1;
    uint32_t seed=1;
    float attackMs=10,releaseMs=100,sensitivity=1;
    ModCurve curve=ModCurve::Linear;
    unsigned pointCount=0;
    ModPoint points[max_mod_points]{};
};
struct Effect {
    Kind kind; float a=0, b=0, c=0; bool bypass=false;
    const ModLane* modulation=nullptr; unsigned modulationCount=0;
    float wetMix=100.f; // percent, linear parallel blend, 0 skips DSP
    // Additional controls, appended to preserve existing aggregate initialization.
    float extra[max_parameters-3]{};
    float& parameter(unsigned i) noexcept {return i==0?a:i==1?b:i==2?c:extra[i-3];}
    float parameter(unsigned i) const noexcept {return i==0?a:i==1?b:i==2?c:extra[i-3];}
};
struct Buffer { float* data; std::size_t count; std::size_t capacity; unsigned rate = sample_rate; };
enum class Status { Ok, Invalid, CapacityExceeded, Cancelled, NonFinite };
struct Parameter { const char* id; const char* unit; float minimum; float maximum; float initial; bool nyquistBound; bool integer = false; };
struct Descriptor { Kind kind; const char* id; const char* category; unsigned version; unsigned parameterCount; Parameter parameters[max_parameters]; bool changesLength; bool wholeBuffer; };
struct NodeMetrics { std::size_t index; Kind kind; std::size_t inputSamples; std::size_t outputSamples; uint64_t elapsedUs; bool measured; Status status; std::size_t scratchSamples = 0; unsigned fftSize = 0; std::size_t fftForwardFrames = 0, fftInverseFrames = 0; std::size_t wsolaFrames = 0, wsolaComparisons = 0, wsolaFilterTaps = 0; unsigned eventSlices = 0; std::size_t eventAnalysisSamples = 0, eventJoins = 0; std::size_t blendSamples = 0; };
struct Hooks {
    void* user = nullptr;
    bool (*cancelled)(void*) = nullptr;
    uint64_t (*clockUs)(void*) = nullptr;
    void (*nodeComplete)(void*, const NodeMetrics&) = nullptr;
    // Boundaries are valid only during this callback, in node-input sample coordinates.
    // Includes 0 and input length; float indices are exact below max_buffer_samples.
    void (*eventMap)(void*, std::size_t nodeIndex, const float* boundaries, unsigned boundaryCount) = nullptr;
};
// One shared decay window is appended at the first active tail-generating node.
struct TailConfig { float durationMs = 1000.f; float fadeMs = 100.f; };
struct TailResult { std::size_t requestedSamples = 0, paddedSamples = 0, fadeSamples = 0; };
struct TrimConfig {
    float minRms = 0.001f; // linear amplitude, -60 dBFS
    float noiseMultiplier = 3.0f;
    float peakFraction = 0.2f;
    float windowMs = 10.0f;
    float paddingMs = 50.0f;
    float fadeMs = 3.0f;
};
struct TrimResult { std::size_t first = 0; std::size_t last = 0; float threshold = 0; bool silent = false; };
struct ResamplerWorkspace {
    static constexpr unsigned phases = 64, taps = 64;
    float kernel[phases][taps];
    float cachedCutoff = -1.f;
    uint64_t cachedPhases = 0; // Each bit marks one fully constructed phase.
};
bool supported_rate(unsigned rate) noexcept;
const Descriptor* descriptors(std::size_t& count) noexcept;
const char* name(Kind k) noexcept;
// The catalog exposes only genuinely supported dynamic parameters.
bool modulatable(Kind kind,unsigned parameter) noexcept;
// Fixed node-local reusable scratch; granular/spectral nodes may additionally copy their input.
std::size_t workspace_samples(const Effect& effect, unsigned rate) noexcept;
struct ChainPlan { std::size_t peakSamples=0, scratchSamples=0, outputSamples=0, tailSamples=0, requestedTailSamples=0; };
// No audio memory access. Shared by the renderer and process(), usable on ESP.
Status plan_chain(std::size_t inputSamples, std::size_t capacity, unsigned rate,
                  const Effect* chain, std::size_t count, ChainPlan& result,
                  const Hooks& hooks = {}, const TailConfig& tail = {},
                  std::size_t scratchLimit = max_buffer_samples) noexcept;
// Preflights all lengths/parameters before modifying data. On cancellation/error
// during processing, output is invalid and must not be played. Caller retains dry PCM.
Status process(Buffer& audio, Buffer scratch, const Effect* chain, std::size_t count, const Hooks& hooks = {}, const TailConfig& tail = {}, TailResult* tailResult = nullptr) noexcept;
Status trim(Buffer& audio, const TrimConfig& config, TrimResult& result, const Hooks& hooks = {}) noexcept;
// Explicit separate input/output buffers; caller owns the kernel workspace.
// Import sources may be 8–192 kHz; target must be a supported engine rate,
// with a maximum conversion ratio of 6 in either direction.
Status resample(const Buffer& input, Buffer& output, unsigned outputRate, ResamplerWorkspace& work, const Hooks& hooks = {}) noexcept;
Status pcm16_to_float(const int16_t* input, std::size_t count, Buffer& output, unsigned rate) noexcept;
Status float_to_pcm16(const Buffer& input, int16_t* output, std::size_t capacity, float ceiling = 1.0f) noexcept;
// Digital peak ceiling only; acoustic safety requires physical gain + measured SPL.
void peak_limit(Buffer audio, float ceiling) noexcept;
// Gated block RMS (not LUFS), bounded gain and peak ceiling. Returns applied linear gain.
Status normalize_rms(Buffer audio, float targetDb, float ceiling, float& gain,
                     const Hooks& hooks = {}) noexcept;
}


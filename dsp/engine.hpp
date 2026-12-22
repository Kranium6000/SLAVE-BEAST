#pragma once
#include <cstddef>
#include <cstdint>

namespace soundbox {
constexpr unsigned sample_rate = 48000;
constexpr float max_samples_peak = 1.0f;
enum class Kind { Gain, Reverse, Ring, Echo, Rate };
struct Effect { Kind kind; float a = 0.0f; float b = 0.0f; };
struct Buffer { float* data; std::size_t count; std::size_t capacity; };
enum class Status { Ok, Invalid, CapacityExceeded };
Status process(Buffer& audio, Buffer scratch, const Effect* chain, std::size_t count) noexcept;
// Digital peak ceiling only. Physical listening level must be measured and limited separately.
void peak_limit(Buffer audio, float ceiling) noexcept;
const char* name(Kind k) noexcept;
}

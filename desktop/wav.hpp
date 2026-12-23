#pragma once
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace slavebeast::desktop {
struct Audio {
    unsigned rate=0, channels=0, bits=0;
    bool floating=false;
    std::vector<float> mono;
};
// RIFF WAVE, mono/stereo, PCM 8/16/24/32 or float32, including extensible
// subformat. Downmix via arithmetic mean. Reject over-limit files before allocation.
Audio read_wav(const std::filesystem::path& path, double max_seconds);
void write_pcm16(const std::filesystem::path& path,unsigned rate,const std::vector<int16_t>& data);
}

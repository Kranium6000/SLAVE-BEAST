// Initial bring-up probe. Intentionally no GPIO, I2S, amplifier or battery control.
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "esp_psram.h"
#include "engine.hpp"

extern "C" void app_main() {
    constexpr const char* tag="soundbox";
    ESP_LOGI(tag, "Bring-up probe; no audio or GPIO output enabled");
    ESP_LOGI(tag, "free internal RAM: %u", (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
    ESP_LOGI(tag, "free PSRAM: %u", (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    if (!esp_psram_is_initialized()) {
        ESP_LOGE(tag, "PSRAM not initialized; check actual module and SDK configuration");
        return;
    }
    float audio[]={0.1f, 0.2f, 0.3f}; float scratch[3]={};
    soundbox::Buffer x{audio,3,3}, t{scratch,0,3};
    const soundbox::Effect reverse{soundbox::Kind::Reverse};
    const auto rc=soundbox::process(x,t,&reverse,1);
    ESP_LOGI(tag, "DSP probe: %s", rc==soundbox::Status::Ok && audio[0]==0.3f ? "PASS":"FAIL");
}

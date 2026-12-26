#pragma once

#include "codecs/no_audio_codec.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
#include <esp_log.h>

#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
#include "audio/audio_playback_diagnostics.h"
#include "audio/audio_signal_stats.h"
#endif

class N16R8SpeakerPcm16Codec final
    : public NoAudioCodecSimplex {

public:
    N16R8SpeakerPcm16Codec(
        int input_sample_rate,
        int output_sample_rate,
        gpio_num_t spk_bclk,
        gpio_num_t spk_ws,
        gpio_num_t spk_dout,
        i2s_std_slot_mask_t spk_slot_mask,
        gpio_num_t mic_sck,
        gpio_num_t mic_ws,
        gpio_num_t mic_din,
        i2s_std_slot_mask_t mic_slot_mask,
        int input_pcm_shift
    )
        : NoAudioCodecSimplex(
            input_sample_rate,
            output_sample_rate,
            spk_bclk,
            spk_ws,
            spk_dout,
            spk_slot_mask,
            mic_sck,
            mic_ws,
            mic_din,
            mic_slot_mask,
            input_pcm_shift
        ) {

        // TX is initialized but not enabled yet.
        // Change only speaker slots.
        // RX microphone remains unchanged.

        i2s_std_slot_config_t slot =
            I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
                I2S_DATA_BIT_WIDTH_16BIT,
                I2S_SLOT_MODE_MONO
            );

        slot.slot_bit_width =
            I2S_SLOT_BIT_WIDTH_16BIT;

        slot.slot_mask = spk_slot_mask;

        ESP_ERROR_CHECK(
            i2s_channel_reconfig_std_slot(
                tx_handle_,
                &slot
            )
        );

        ESP_LOGI(
            "N16R8_PCM16",
            "TX configured: %d Hz, 16-bit, mono",
            output_sample_rate
        );
    }

protected:
    int Write(
        const int16_t* data,
        int samples
    ) override {

        if (data == nullptr || samples <= 0) {
            return 0;
        }

        std::lock_guard<std::mutex>
            lock(data_if_mutex_);

        std::vector<int16_t> buffer(samples);

        // Preserve the existing quadratic volume curve.

        const int volume =
            std::clamp(output_volume_, 0, 100);

        const double gain =
            std::pow(volume / 100.0, 2.0);

        for (int i = 0; i < samples; ++i) {
            const long value =
                std::lround(data[i] * gain);

            buffer[i] = static_cast<int16_t>(
                std::clamp(value, -32768L, 32767L)
            );
        }

#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
        pre_volume_stats_.RecordPcm16("n16r8_s16_pre_volume", data, samples,
                                      output_sample_rate_);
        post_volume_stats_.RecordPcm16("n16r8_s16_post_volume", buffer.data(), samples,
                                       output_sample_rate_);
#endif

        const size_t expected =
            samples * sizeof(int16_t);

        size_t written = 0;

#if AIVA_HAS_I2S_TX_DRAIN_PROOF

        portENTER_CRITICAL(&drain_mux_);
        drain_fence_.BeginWrite();
        portEXIT_CRITICAL(&drain_mux_);

#endif

#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
        const int64_t diagnostic_write_begin_us = esp_timer_get_time();
#endif
        const auto result = i2s_channel_write(
            tx_handle_,
            buffer.data(),
            expected,
            &written,
            portMAX_DELAY
        );
#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
        const int64_t diagnostic_write_end_us = esp_timer_get_time();
#endif

#if AIVA_HAS_I2S_TX_DRAIN_PROOF

        portENTER_CRITICAL(&drain_mux_);

        drain_fence_.EndWrite(
            result == ESP_OK &&
            written == expected
        );

        portEXIT_CRITICAL(&drain_mux_);

#endif

#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
        // Preserve the original immediate fence update before serial/heap work.
        diagnostics_.RecordWrite(result, written, expected, output_sample_rate_, 16, 16,
                                 volume, diagnostic_write_begin_us, diagnostic_write_end_us);
#endif

        if (result != ESP_OK ||
            written != expected) {

            ESP_LOGE(
                "N16R8_PCM16",
                "TX write failed: %d, %u/%u",
                static_cast<int>(result),
                static_cast<unsigned>(written),
                static_cast<unsigned>(expected)
            );

            return 0;
        }

        return static_cast<int>(
            written / sizeof(int16_t)
        );
    }

private:
#if CONFIG_AIVA_AUDIO_DIAGNOSTICS
    AudioPlaybackDiagnostics diagnostics_;
    AudioSignalStats pre_volume_stats_;
    AudioSignalStats post_volume_stats_;
#endif
};

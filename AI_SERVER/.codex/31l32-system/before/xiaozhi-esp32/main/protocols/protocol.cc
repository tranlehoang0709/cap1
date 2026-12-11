#include "protocol.h"
#include "assets.h"

#include <esp_log.h>

#define TAG "Protocol"

void Protocol::AddTextFontCapabilities(cJSON* root) {
    auto capability = Assets::GetInstance().text_font_capability();
    cJSON* features = cJSON_GetObjectItem(root, "features");
    if (cJSON_IsObject(features)) {
        cJSON_AddBoolToObject(features, "glyph_push", capability.glyph_push);
    }

    if (!capability.glyph_push) {
        return;
    }
    cJSON* font = cJSON_CreateObject();
    cJSON_AddStringToObject(font, "bundle", capability.bundle.c_str());
    cJSON_AddStringToObject(font, "charset", capability.charset.c_str());
    cJSON_AddNumberToObject(font, "size", capability.size);
    cJSON_AddNumberToObject(font, "bpp", capability.bpp);
    cJSON_AddItemToObject(root, "text_font", font);
}

void Protocol::OnIncomingJson(std::function<void(const cJSON* root)> callback) {
    on_incoming_json_ = callback;
}

void Protocol::OnIncomingAudio(
    std::function<void(std::unique_ptr<AudioStreamPacket> packet)> callback) {
    on_incoming_audio_ = callback;
}

void Protocol::OnAudioChannelOpened(std::function<void()> callback) {
    on_audio_channel_opened_ = callback;
}

void Protocol::OnAudioChannelClosed(std::function<void()> callback) {
    on_audio_channel_closed_ = callback;
}

void Protocol::OnNetworkError(std::function<void(const std::string& message)> callback) {
    on_network_error_ = callback;
}

void Protocol::OnConnected(std::function<void()> callback) { on_connected_ = callback; }

void Protocol::OnDisconnected(std::function<void()> callback) { on_disconnected_ = callback; }

void Protocol::SetError(const std::string& message) {
    error_occurred_ = true;
    if (on_network_error_ != nullptr) {
        on_network_error_(message);
    }
}

void Protocol::SendAbortSpeaking(AbortReason reason, const std::string& turn_id) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\",\"type\":\"abort\"";
    if (!turn_id.empty()) {
        message += ",\"turn_id\":\"" + turn_id + "\"";
    }
    if (reason == kAbortReasonWakeWordDetected) {
        message += ",\"reason\":\"wake_word_detected\"";
    }
    message += "}";
    SendText(message);
}

void Protocol::SendWakeWordDetected(const std::string& wake_word) {
    std::string json = "{\"session_id\":\"" + session_id_ +
                       "\",\"type\":\"listen\",\"state\":\"detect\",\"text\":\"" + wake_word +
                       "\"}";
    if (SendText(json)) {
        ESP_LOGI(TAG, "Sent listen.detect for wake word");
    } else {
        ESP_LOGW(TAG, "Failed to send listen.detect");
    }
}

void Protocol::SendStartListening(ListeningMode mode) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\"";
    message += ",\"type\":\"listen\",\"state\":\"start\"";
    if (mode == kListeningModeRealtime) {
        message += ",\"mode\":\"realtime\"";
    } else if (mode == kListeningModeAutoStop) {
        message += ",\"mode\":\"auto\"";
    } else {
        message += ",\"mode\":\"manual\"";
    }
    message += "}";
    ESP_LOGI(TAG, "Sending listen.start mode=%s session_present=%d", mode == kListeningModeRealtime ? "realtime" : (mode == kListeningModeAutoStop ? "auto" : "manual"), !session_id_.empty());
    if (SendText(message)) {
        ESP_LOGI(TAG, "Sent listen.start");
    } else {
        ESP_LOGW(TAG, "Failed to send listen.start");
    }
}

void Protocol::SendStopListening() {
    std::string message =
        "{\"session_id\":\"" + session_id_ + "\",\"type\":\"listen\",\"state\":\"stop\"}";
    const bool sent = SendText(message);
    ESP_LOGI(TAG, "listen.stop sent=%d", sent);
}

void Protocol::SendMcpMessage(const std::string& payload) {
    std::string message =
        "{\"session_id\":\"" + session_id_ + "\",\"type\":\"mcp\",\"payload\":" + payload + "}";
    SendText(message);
}

bool Protocol::IsTimeout() const {
    const int kTimeoutSeconds = 120;
    auto now = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::seconds>(now - last_incoming_time_);
    bool timeout = duration.count() > kTimeoutSeconds;
    if (timeout) {
        ESP_LOGE(TAG, "Channel timeout %ld seconds", (long)duration.count());
    }
    return timeout;
}

bool Protocol::SendPlaybackEvent(const char* state, const std::string& turn,
                                 const std::string& playback, uint32_t chunks, uint32_t played) {
    if (!HasHalfDuplexPlayback()) return false;
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "playback");
    cJSON_AddStringToObject(root, "state", state);
    cJSON_AddStringToObject(root, "session_id", session_id_.c_str());
    cJSON_AddStringToObject(root, "turn_id", turn.c_str());
    cJSON_AddStringToObject(root, "playback_id", playback.c_str());
    cJSON_AddNumberToObject(root, "audio_chunks", chunks);
    if (played != UINT32_MAX && HasPlaybackProgress())
        cJSON_AddNumberToObject(root, "played_chunks", played);
    char* encoded = cJSON_PrintUnformatted(root);
    bool sent = encoded != nullptr && SendText(encoded);
    cJSON_free(encoded);
    cJSON_Delete(root);
    return sent;
}

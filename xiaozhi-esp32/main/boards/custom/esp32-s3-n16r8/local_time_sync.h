#pragma once
#include "local_time_policy.h"
#include <atomic>
#include <ctime>
#include <esp_event.h>
#include <esp_netif.h>
#include <esp_sntp.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <esp_log.h>

namespace n16r8 {
inline std::atomic<bool> time_network_ready{false};
inline void RegisterLocalTimeSync() {
    static bool registered = false;
    if (registered) return;
    esp_event_handler_instance_t ip_handler, wifi_handler;
    if (esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP,
        [](void*, esp_event_base_t, int32_t, void*) {
            time_network_ready.store(true);
            ESP_LOGI("N16R8_TIME", "IP acquired event observed");
        }, nullptr, &ip_handler) != ESP_OK) {
        ESP_LOGE("N16R8_TIME", "Cannot register IP handler; WSS remains blocked");
        return;
    }
    if (esp_event_handler_instance_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED,
        [](void*, esp_event_base_t, int32_t, void*) {
            time_network_ready.store(false);
            ESP_LOGI("N16R8_TIME", "WiFi disconnected event observed");
        }, nullptr, &wifi_handler) != ESP_OK) {
        esp_event_handler_instance_unregister(IP_EVENT, IP_EVENT_STA_GOT_IP, ip_handler);
        ESP_LOGE("N16R8_TIME", "Cannot register disconnect handler; WSS remains blocked");
        return;
    }
    const BaseType_t created = xTaskCreate([](void*) {
        TimePolicy policy;
        bool ready_logged = false;
        while (true) {
            if (time_network_ready.load()) policy.OnIp(); else policy.OnDisconnect();
            const bool valid = TimePolicy::ValidUtc(std::time(nullptr));
            const auto action = policy.Poll(esp_timer_get_time() / 1000, valid);
            if (action != TimePolicy::Action::None && esp_sntp_enabled()) esp_sntp_stop();
            if (action == TimePolicy::Action::StartServer) {
                esp_sntp_setoperatingmode(ESP_SNTP_OPMODE_POLL);
                esp_sntp_set_time_sync_notification_cb([](struct timeval*) {
                    ESP_LOGI("N16R8_TIME", "SNTP synchronization callback observed");
                });
                esp_sntp_setservername(0, TimePolicy::Server(policy.server()));
                esp_sntp_init();
                ESP_LOGI("N16R8_TIME", "SNTP attempt server=%s timeout_ms=15000", TimePolicy::Server(policy.server()));
            } else if (action == TimePolicy::Action::Stop && !valid && time_network_ready.load()) {
                ESP_LOGW("N16R8_TIME", "SNTP cycle timed out; WSS remains blocked, retry in 60s");
            }
            if (valid && !ready_logged) { ESP_LOGI("N16R8_TIME", "System UTC time validated"); ready_logged = true; }
            if (!valid) ready_logged = false;
            vTaskDelay(pdMS_TO_TICKS(250));
        }
    }, "n16r8_time", 4096, nullptr, 2, nullptr);
    if (created != pdPASS) {
        esp_event_handler_instance_unregister(IP_EVENT, IP_EVENT_STA_GOT_IP, ip_handler);
        esp_event_handler_instance_unregister(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, wifi_handler);
        time_network_ready.store(false);
        ESP_LOGE("N16R8_TIME", "Cannot create time worker; WSS remains blocked");
        return;
    }
    registered = true;
}
}

#pragma once

// N16R8 WSS/TLS diagnostics (log only). Whole file is empty unless
// CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC=y. Never logs tokens, keys, passwords, SSID or URLs.

#include "sdkconfig.h"

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC

#include <esp_event.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <cstdio>

// Provided by the shared EspSsl layer (78__esp-ml307 esp_ssl.cc).
extern "C" void aiva_tls_diag_set_wifi_probe(void (*probe)(char*, size_t));

namespace n16r8diag {

static constexpr const char* kTag = "TLSDIAG";

static inline long long NowMs() { return (long long)(esp_timer_get_time() / 1000); }

// "rssi=-55 ps=2" (ps: 0 none, 1 min modem, 2 max modem) for the EspSsl snapshots.
static inline void WifiProbe(char* out, size_t len) {
    wifi_ap_record_t ap = {};
    wifi_ps_type_t ps = WIFI_PS_NONE;
    int rssi_ok = esp_wifi_sta_get_ap_info(&ap);
    int ps_ok = esp_wifi_get_ps(&ps);
    snprintf(out, len, "rssi=%d%s ps=%d%s", rssi_ok == ESP_OK ? (int)ap.rssi : 0, rssi_ok == ESP_OK ? "" : "(n/a)",
             ps_ok == ESP_OK ? (int)ps : -1, ps_ok == ESP_OK ? "" : "(n/a)");
}

static inline void Snap(const char* label) {
    char wifi[48];
    WifiProbe(wifi, sizeof(wifi));
    ESP_LOGI(kTag, "[%lldms][%s] %s heap_free=%u heap_largest=%u int_free=%u int_largest=%u %s", NowMs(),
             pcTaskGetName(nullptr), label, (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT), wifi);
}

// Event handler only logs; it runs on the default event loop task.
static inline void OnEvent(void*, esp_event_base_t base, int32_t id, void* data) {
    if (base == WIFI_EVENT) {
        switch (id) {
            case WIFI_EVENT_STA_DISCONNECTED: {
                auto* d = static_cast<wifi_event_sta_disconnected_t*>(data);
                ESP_LOGW(kTag, "[%lldms] WIFI_EVENT_STA_DISCONNECTED reason=%d rssi=%d", NowMs(),
                         d ? (int)d->reason : -1, d ? (int)d->rssi : 0);
                Snap("wifi disconnected");
                break;
            }
            case WIFI_EVENT_STA_CONNECTED:
                ESP_LOGI(kTag, "[%lldms] WIFI_EVENT_STA_CONNECTED", NowMs());
                break;
            case WIFI_EVENT_STA_BEACON_TIMEOUT:
                ESP_LOGW(kTag, "[%lldms] WIFI_EVENT_STA_BEACON_TIMEOUT", NowMs());
                break;
            case WIFI_EVENT_STA_BSS_RSSI_LOW:
                ESP_LOGW(kTag, "[%lldms] WIFI_EVENT_STA_BSS_RSSI_LOW", NowMs());
                break;
            default:
                break;
        }
    } else if (base == IP_EVENT) {
        if (id == IP_EVENT_STA_GOT_IP) {
            ESP_LOGI(kTag, "[%lldms] IP_EVENT_STA_GOT_IP", NowMs());
        } else if (id == IP_EVENT_STA_LOST_IP) {
            ESP_LOGW(kTag, "[%lldms] IP_EVENT_STA_LOST_IP", NowMs());
        }
    }
}

// Call once after the default event loop exists (after WifiManager::Initialize).
static inline void Register() {
    aiva_tls_diag_set_wifi_probe(&WifiProbe);
    esp_err_t a = esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &OnEvent, nullptr);
    esp_err_t b = esp_event_handler_register(IP_EVENT, ESP_EVENT_ANY_ID, &OnEvent, nullptr);
    ESP_LOGI(kTag, "diagnostics enabled; event handlers wifi=0x%x ip=0x%x", (unsigned)a, (unsigned)b);
}

}  // namespace n16r8diag

#endif  // CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC

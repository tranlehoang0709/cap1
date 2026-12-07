#ifndef _ESP_SSL_DIAG_H_
#define _ESP_SSL_DIAG_H_

// Log-only TLS diagnostics. Compiled in ONLY when CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC=y;
// otherwise this header is empty and EspSsl compiles to the original code.
// Never log tokens, keys, passwords or session keys here.

#include "sdkconfig.h"

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC

#include <esp_log.h>
#include <esp_timer.h>
#include <esp_heap_caps.h>
#include <esp_tls.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <mbedtls/ssl.h>
#include <sys/socket.h>
#include <cerrno>
#include <cstdint>
#include <cstdio>

#define TLSDIAG_TAG "TLSDIAG"

extern "C" {
typedef void (*aiva_tls_wifi_probe_t)(char* out, size_t out_len);
// Board registers a callback that writes "rssi=.. ps=.." (no secrets) into out.
void aiva_tls_diag_set_wifi_probe(aiva_tls_wifi_probe_t probe);
void aiva_tls_diag_wifi_text(char* out, size_t out_len);
}

namespace tlsdiag {

static inline int64_t now_ms() { return esp_timer_get_time() / 1000; }

static inline const char* task_name() {
    const char* n = pcTaskGetName(nullptr);
    return n ? n : "?";
}

// Heap, Wi-Fi and timing snapshot at a milestone.
static inline void snap(const char* label) {
    char wifi[64];
    aiva_tls_diag_wifi_text(wifi, sizeof(wifi));
    ESP_LOGI(TLSDIAG_TAG, "[%lldms][%s] %s heap_free=%u heap_largest=%u int_free=%u int_largest=%u %s",
             (long long)now_ms(), task_name(), label,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT), wifi);
}

// errno and SO_ERROR captured at the moment of a failure (errno read first).
static inline void sockerr(const char* label, int fd) {
    int saved_errno = errno;
    int so_err = -1;
    socklen_t len = sizeof(so_err);
    int rc = -1;
    if (fd >= 0) {
        rc = getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_err, &len);
    }
    ESP_LOGI(TLSDIAG_TAG, "[%lldms][%s] %s fd=%d errno=%d SO_ERROR=%d (getsockopt rc=%d)",
             (long long)now_ms(), task_name(), label, fd, saved_errno, so_err, rc);
}

// TLS version, ciphersuite and certificate verify result of a (possibly partial) session.
static inline void tls_info(const char* label, esp_tls_t* tls) {
    if (tls == nullptr) {
        return;
    }
    auto* ssl = static_cast<const mbedtls_ssl_context*>(esp_tls_get_ssl_context(tls));
    if (ssl == nullptr) {
        return;
    }
    const char* ver = mbedtls_ssl_get_version(ssl);
    const char* cs = mbedtls_ssl_get_ciphersuite(ssl);
    uint32_t vr = mbedtls_ssl_get_verify_result(ssl);
    esp_tls_conn_state_t st = ESP_TLS_INIT;
    esp_tls_get_conn_state(tls, &st);
    ESP_LOGI(TLSDIAG_TAG, "[%lldms] %s conn_state=%d version=%s ciphersuite=%s verify_flags=0x%x%s",
             (long long)now_ms(), label, (int)st, ver ? ver : "n/a", cs ? cs : "n/a", (unsigned)vr,
             vr == 0xFFFFFFFFu ? " (not evaluated)" : (vr == 0 ? " (verified OK)" : " (VERIFY FAILED)"));
}

static inline const char* state_name(int s) {
    switch (s) {
        case ESP_TLS_INIT: return "INIT";
        case ESP_TLS_CONNECTING: return "CONNECTING";
        case ESP_TLS_HANDSHAKE: return "HANDSHAKE";
        case ESP_TLS_FAIL: return "FAIL";
        case ESP_TLS_DONE: return "DONE";
        default: return "?";
    }
}

}  // namespace tlsdiag

#endif  // CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC

#endif  // _ESP_SSL_DIAG_H_

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
#define MBEDTLS_ALLOW_PRIVATE_ACCESS  // read conf->f_dbg to chain the original esp-tls debug logger
#endif
#include "esp_ssl.h"
#include <esp_log.h>
#include <esp_crt_bundle.h>
#include <cstring>
#include <unistd.h>
#include "esp_ssl_diag.h"
#if CONFIG_AIVA_N16R8_TLS_FAST_HANDSHAKE
#include <mbedtls/ssl_ciphersuites.h>
#endif

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
#include <sys/socket.h>
static aiva_tls_wifi_probe_t s_wifi_probe = nullptr;
extern "C" void aiva_tls_diag_set_wifi_probe(aiva_tls_wifi_probe_t probe) { s_wifi_probe = probe; }
extern "C" void aiva_tls_diag_wifi_text(char* out, size_t out_len) {
    if (out_len == 0) return;
    out[0] = 0;
    if (s_wifi_probe) s_wifi_probe(out, out_len);
}
#endif

static const char *TAG = "EspSsl";

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
// Per-phase TLS timing from the existing mbedtls INFO debug lines (no new crypto hooks).
// Format: "TLSDIAG-T +<ms since ClientHello write> d=<ms since previous mark> <phase>".
// Only fixed phase names are logged; no handshake payload/keys.
static int64_t s_t_ch = 0, s_t_prev = 0;
static void (*s_orig_dbg)(void*, int, const char*, int, const char*) = nullptr;
static void aiva_tls_dbg(void* ctx, int level, const char* file, int line, const char* str) {
    if (s_orig_dbg) s_orig_dbg(ctx, level, file, line, str);
    static const struct { const char* m; const char* name; } k[] = {
        {"=> write client hello", "ClientHello begin"},
        {"<= write client hello", "ClientHello sent"},
        {"=> parse server hello", "ServerHello parse begin (received)"},
        {"<= parse server hello", "ServerHello parsed"},
        {"=> parse certificate", "Certificate parse+chain verify begin"},
        {"<= parse certificate", "Certificate parse+chain verify end"},
        {"=> parse server key exchange", "ServerKeyExchange parse+sig verify begin"},
        {"<= parse server key exchange", "ServerKeyExchange parse+sig verify end"},
        {"<= parse server hello done", "ServerHelloDone parsed"},
        {"=> write client key exchange", "CKE begin (ECDHE keygen+shared secret merged)"},
        {"<= write client key exchange", "CKE end"},
        {"=> write change cipher spec", "ClientChangeCipherSpec begin"},
        {"<= write change cipher spec", "ClientChangeCipherSpec sent"},
        {"<= parse finished", "Server Finished parsed (handshake complete)"},
    };
    if (!str) return;
    for (const auto& e : k) {
        if (strstr(str, e.m)) {
            int64_t t = tlsdiag::now_ms();
            if (e.m[3] == 'w' && strstr(e.m, "client hello") && e.m[0] == '=') { s_t_ch = t; s_t_prev = t; }
            ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T +%lldms d=%lldms %s", (long long)(t - s_t_ch), (long long)(t - s_t_prev), e.name);
            s_t_prev = t;
            return;
        }
    }
}

// Chain the TLSDIAG-T debug logger in front of the original esp-tls one (idempotent).
static void aiva_tls_install_dbg(esp_tls_t* tls) {
    auto* sctx = static_cast<mbedtls_ssl_context*>(esp_tls_get_ssl_context(tls));
    if (sctx && sctx->MBEDTLS_PRIVATE(conf)) {
        auto* conf = const_cast<mbedtls_ssl_config*>(sctx->MBEDTLS_PRIVATE(conf));
        if (conf->MBEDTLS_PRIVATE(f_dbg) == aiva_tls_dbg) return;
        s_orig_dbg = conf->MBEDTLS_PRIVATE(f_dbg);
        mbedtls_ssl_conf_dbg(conf, aiva_tls_dbg, conf->MBEDTLS_PRIVATE(p_dbg));
    }
}
#endif

#if CONFIG_AIVA_N16R8_TLS_FAST_HANDSHAKE
// Offer only ECDHE-RSA-AES128-GCM so the edge sends its (faster to verify) RSA chain.
// Must outlive the connection (esp_tls keeps the pointer); list is 0-terminated.
// Cert bundle + hostname verification are untouched.
static const int s_aiva_fast_ciphersuites[] = {MBEDTLS_TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256, 0};
#endif

EspSsl::EspSsl() {
    event_group_ = xEventGroupCreate();
}

EspSsl::~EspSsl() {
    Disconnect();

    if (event_group_ != nullptr) {
        vEventGroupDelete(event_group_);
        event_group_ = nullptr;
    }
}

bool EspSsl::Connect(const std::string& host, int port) {
    if (tls_client_ != nullptr) {
        ESP_LOGE(TAG, "tls client has been initialized");
        return false;
    }

    tls_client_ = esp_tls_init();
    if (tls_client_ == nullptr) {
        ESP_LOGE(TAG, "Failed to initialize TLS");
        return false;
    }

    esp_tls_cfg_t cfg = {};
    cfg.crt_bundle_attach = esp_crt_bundle_attach;
#if CONFIG_AIVA_N16R8_TLS_FAST_HANDSHAKE
    cfg.ciphersuites_list = s_aiva_fast_ciphersuites;
#endif

#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
    // Same loop as esp_tls_conn_new_sync() with cfg.timeout_ms == 0 (no timeout),
    // observed per call so each state transition is timestamped.
    const int64_t diag_t0 = tlsdiag::now_ms();
    ESP_LOGI(TLSDIAG_TAG, "connect begin host/SNI/verify-name=%s port=%d (esp_tls: cert bundle, hostname verified)",
             host.c_str(), port);
    tlsdiag::snap("connect begin");
#if CONFIG_AIVA_N16R8_TLS_FAST_HANDSHAKE
    ESP_LOGI(TLSDIAG_TAG, "TLS_FAST_HANDSHAKE on: offering only ECDHE-RSA-AES128-GCM-SHA256 (negotiated suite/time logged at handshake end; mbedtls INFO lines timestamp ServerHello..CKE)");
#endif
    int diag_last_state = -1;
    int diag_fd_logged = 0;
    int diag_hooked = 0;
    int diag_calls = 0;
    int64_t diag_t_hs = 0;
    s_t_ch = s_t_prev = diag_t0;
    int ret;
#if CONFIG_AIVA_N16R8_TLS_WIRE_DIAG
    // The handshake runs inside the first (blocking) conn_new_async call, so the dbg hook and the
    // BIO wrappers must be armed before it: wire::begin() arms them, the first send installs the hook.
    tlsdiag::wire::begin(tls_client_, aiva_tls_install_dbg);
    ESP_LOGI(TLSDIAG_TAG, "TLSWIRE armed (BIO send/recv wrappers + dbg hook installed at first send)");
#endif
    while (true) {
        const int64_t diag_c0 = tlsdiag::now_ms();
        ret = esp_tls_conn_new_async(host.c_str(), host.length(), port, &cfg, tls_client_);
        if (diag_calls++ == 0) {
            ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T dns: first conn_new call (blocking getaddrinfo + socket + non-blocking connect start) took %lldms",
                     (long long)(tlsdiag::now_ms() - diag_c0));
        }
        esp_tls_conn_state_t st = ESP_TLS_INIT;
        esp_tls_get_conn_state(tls_client_, &st);
        if (st == ESP_TLS_HANDSHAKE && !diag_hooked) {
            diag_hooked = 1;
            diag_t_hs = tlsdiag::now_ms();
            ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T tcp_connect: state HANDSHAKE reached %lldms after connect begin (includes DNS above; TCP connect alone not separable in esp_tls API, = this minus dns)", (long long)(diag_t_hs - diag_t0));
            aiva_tls_install_dbg(tls_client_);
        }
        if ((int)st != diag_last_state) {
            diag_last_state = (int)st;
            ESP_LOGI(TLSDIAG_TAG, "[%lldms] +%lldms state=%s ret=%d", (long long)tlsdiag::now_ms(),
                     (long long)(tlsdiag::now_ms() - diag_t0), tlsdiag::state_name((int)st), ret);
        }
        int fd_probe = -1;
        if (!diag_fd_logged && esp_tls_get_conn_sockfd(tls_client_, &fd_probe) == ESP_OK && fd_probe >= 0) {
            diag_fd_logged = 1;
            ESP_LOGI(TLSDIAG_TAG, "[%lldms] +%lldms socket created fd=%d (TCP connect in progress/done)",
                     (long long)tlsdiag::now_ms(), (long long)(tlsdiag::now_ms() - diag_t0), fd_probe);
        }
        if (ret != 0) break;
    }
#if CONFIG_AIVA_N16R8_TLS_WIRE_DIAG
    tlsdiag::wire::end();
    {
        auto* wssl = static_cast<const mbedtls_ssl_context*>(esp_tls_get_ssl_context(tls_client_));
        if (wssl) {
            const char* wname = mbedtls_ssl_get_ciphersuite(wssl);
            const char* wver = mbedtls_ssl_get_version(wssl);
            ESP_LOGI(TLSDIAG_TAG, "TLSWIRE negotiated (ret=%d): version=%s ciphersuite=%s (group: see TLSWIRE ServerKeyExchange line; mbedtls does not expose it after handshake)",
                     ret, wver ? wver : "n/a", wname ? wname : "n/a");
        }
    }
#endif
    ESP_LOGI(TLSDIAG_TAG, "[%lldms] conn_new finished ret=%d total=%lldms last_state=%s", (long long)tlsdiag::now_ms(),
             ret, (long long)(tlsdiag::now_ms() - diag_t0), tlsdiag::state_name(diag_last_state));
    ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T handshake %s: %lldms since handshake start, %lldms since ClientHello write",
             ret == 1 ? "complete" : "FAILED", (long long)(tlsdiag::now_ms() - diag_t_hs), (long long)(tlsdiag::now_ms() - s_t_ch));
    tlsdiag::tls_info(ret == 1 ? "handshake OK" : "handshake FAILED", tls_client_);
    if (ret != 1) {
        int fd_f = -1;
        esp_tls_get_conn_sockfd(tls_client_, &fd_f);
        tlsdiag::sockerr("connect/handshake failure", fd_f);
        ESP_LOGW(TLSDIAG_TAG, "failure stage=%s (CONNECTING=TCP connect/DNS, HANDSHAKE=TLS)",
                 tlsdiag::state_name(diag_last_state));
    }
    tlsdiag::snap(ret == 1 ? "connect done" : "connect failed");
#else
    int ret = esp_tls_conn_new_sync(host.c_str(), host.length(), port, &cfg, tls_client_);
#endif
    if (ret != 1) {
        esp_tls_error_handle_t last_error;
        if (esp_tls_get_error_handle(tls_client_, &last_error) == ESP_OK) {
            int error_code, error_flags;
            esp_err_t err = esp_tls_get_and_clear_last_error(last_error, &error_code, &error_flags);
            last_error_ = err;
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
            ESP_LOGE(TLSDIAG_TAG, "esp_tls error esp_err=0x%x mbedtls_or_sock_code=%d (-0x%x) flags=0x%x",
                     (unsigned)err, error_code, (unsigned)(error_code < 0 ? -error_code : error_code),
                     (unsigned)error_flags);
#endif
            ESP_LOGE(TAG, "Failed to connect to %s:%d, code=0x%x", host.c_str(), port, err);
        } else {
            last_error_ = -1;
            ESP_LOGE(TAG, "Failed to get error handle");
        }
        esp_tls_conn_destroy(tls_client_);
        tls_client_ = nullptr;
        return false;
    }

    connected_ = true;
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
    ESP_LOGI(TLSDIAG_TAG, "[%lldms] TLS connected, starting ssl_receive task", (long long)tlsdiag::now_ms());
#endif

    xEventGroupClearBits(event_group_, ESP_SSL_EVENT_RECEIVE_TASK_EXIT);
    xTaskCreate([](void* arg) {
        EspSsl* ssl = (EspSsl*)arg;
        ssl->ReceiveTask();
        xEventGroupSetBits(ssl->event_group_, ESP_SSL_EVENT_RECEIVE_TASK_EXIT);
        vTaskDelete(NULL);
    }, "ssl_receive", 4096, this, 1, &receive_task_handle_);
    return true;
}

void EspSsl::Disconnect() {
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
    // Records who closes the socket (task + return address; resolve with addr2line on the ELF).
    ESP_LOGW(TLSDIAG_TAG, "[%lldms] Disconnect() called: task=%s caller_pc=%p was_connected=%d recv_task=%p tls=%p",
             (long long)tlsdiag::now_ms(), tlsdiag::task_name(), __builtin_return_address(0),
             (int)connected_, (void*)receive_task_handle_, (void*)tls_client_);
    if (tls_client_ != nullptr) {
        tlsdiag::snap("Disconnect begin");
    }
#endif
    connected_ = false;
    
    // Close socket if it is open
    if (tls_client_ != nullptr) {
        int sockfd;
        ESP_ERROR_CHECK(esp_tls_get_conn_sockfd(tls_client_, &sockfd));
        if (sockfd >= 0) {
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
            ESP_LOGW(TLSDIAG_TAG, "[%lldms] close(fd=%d) by task=%s (ssl_receive may still be blocked in read; esp_tls_conn_destroy closes the same fd later)",
                     (long long)tlsdiag::now_ms(), sockfd, tlsdiag::task_name());
#endif
            close(sockfd);
        }
    
        auto bits = xEventGroupWaitBits(event_group_, ESP_SSL_EVENT_RECEIVE_TASK_EXIT, pdFALSE, pdFALSE, pdMS_TO_TICKS(10000));
        if (!(bits & ESP_SSL_EVENT_RECEIVE_TASK_EXIT)) {
            ESP_LOGE(TAG, "Failed to wait for receive task exit");
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
            ESP_LOGE(TLSDIAG_TAG, "[%lldms] receive task exit wait TIMEOUT (10 s)", (long long)tlsdiag::now_ms());
#endif
        }

        esp_tls_conn_destroy(tls_client_);
        tls_client_ = nullptr;
    }
}

/* CONFIG_MBEDTLS_SSL_RENEGOTIATION should be disabled in sdkconfig.
 * Otherwise, invalid memory access may be triggered.
 */
int EspSsl::Send(const std::string& data) {
    if (!connected_) {
        ESP_LOGE(TAG, "Not connected");
        return -1;
    }

    size_t total_sent = 0;
    size_t data_size = data.size();
    const char* data_ptr = data.data();
    
    while (total_sent < data_size) {
        int ret = esp_tls_conn_write(tls_client_, data_ptr + total_sent, data_size - total_sent);

        if (ret == ESP_TLS_ERR_SSL_WANT_WRITE) {
            continue;
        }

        if (ret <= 0) {
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
            int diag_errno = errno;
            int fd_s = -1;
            esp_tls_get_conn_sockfd(tls_client_, &fd_s);
            ESP_LOGE(TLSDIAG_TAG, "[%lldms] SSL send failed ret=%d (-0x%x) sent=%u/%u", (long long)tlsdiag::now_ms(),
                     ret, (unsigned)(ret < 0 ? -ret : ret), (unsigned)total_sent, (unsigned)data_size);
            errno = diag_errno;
            tlsdiag::sockerr("send failure", fd_s);
            tlsdiag::tls_info("send failure", tls_client_);
            tlsdiag::snap("send failure");
            if (ret == -0x0050 && fd_s >= 0) {
                // Non-destructive, thread-safe peek of the raw TLS record header. A full
                // mbedtls_ssl_read() here would race with the ssl_receive task on the same
                // mbedtls context, so the decrypted alert is taken from that task's read result.
                unsigned char hdr[5] = {0};
                int pk = recv(fd_s, hdr, sizeof(hdr), MSG_PEEK | MSG_DONTWAIT);
                ESP_LOGW(TLSDIAG_TAG, "send -0x50 (conn reset): peek rc=%d errno=%d record_hdr=%02x %02x%02x len=%02x%02x (21=alert)",
                         pk, errno, hdr[0], hdr[1], hdr[2], hdr[3], hdr[4]);
            }
            errno = diag_errno;
#endif
            ESP_LOGE(TAG, "SSL send failed: ret=%d, errno=%d", ret, errno);
            return ret;
        }
        
        total_sent += ret;
    }
    
    return total_sent;
}

void EspSsl::ReceiveTask() {
    std::string data;
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
    bool diag_first = true;
    ESP_LOGI(TLSDIAG_TAG, "[%lldms] ssl_receive task running", (long long)tlsdiag::now_ms());
#endif
    while (connected_) {
        data.resize(1500);
        int ret = esp_tls_conn_read(tls_client_, data.data(), data.size());
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
        // errno/SO_ERROR immediately after the failing/closing read, before anything else.
        if (ret <= 0 && ret != ESP_TLS_ERR_SSL_WANT_READ) {
            int diag_errno = errno;
            int fd_r = -1;
            esp_tls_get_conn_sockfd(tls_client_, &fd_r);
            ESP_LOGE(TLSDIAG_TAG, "[%lldms] SSL read ended ret=%d (-0x%x) %s connected_=%d (0 / -0x7880 = peer close_notify, -0x50 = reset, alert code is in mbedtls INFO log)",
                     (long long)tlsdiag::now_ms(), ret, (unsigned)(ret < 0 ? -ret : ret),
                     ret == 0 ? "EOF" : "ERROR", (int)connected_);
            errno = diag_errno;
            tlsdiag::sockerr("receive end", fd_r);
            tlsdiag::tls_info("receive end", tls_client_);
            tlsdiag::snap("receive end");
        } else if (ret > 0 && diag_first) {
            diag_first = false;
            // WebSocket upgrade status line only (never headers/body).
            char line[48] = {0};
            size_t n = (size_t)ret < sizeof(line) - 1 ? (size_t)ret : sizeof(line) - 1;
            for (size_t i = 0; i < n && data[i] != '\r' && data[i] != '\n'; ++i) line[i] = data[i];
            ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T +%lldms since ClientHello: HTTP Upgrade response (101 status line) received", (long long)(tlsdiag::now_ms() - s_t_ch));
            ESP_LOGI(TLSDIAG_TAG, "[%lldms] first record %d bytes, status line: \"%s\"", (long long)tlsdiag::now_ms(), ret, line);
        }
#endif

        if (ret == ESP_TLS_ERR_SSL_WANT_READ) {
            continue;
        }

        if (ret <= 0) {
            if (ret < 0) {
                ESP_LOGE(TAG, "SSL receive failed: %d", ret);
            }
            connected_ = false;
            // 接收失败或连接断开时调用断连回调
            if (disconnect_callback_) {
                disconnect_callback_();
            }
            break;
        }
        
        if (stream_callback_) {
            data.resize(ret);
            stream_callback_(data);
        }
    }
}

int EspSsl::GetLastError() {
    return last_error_;
}

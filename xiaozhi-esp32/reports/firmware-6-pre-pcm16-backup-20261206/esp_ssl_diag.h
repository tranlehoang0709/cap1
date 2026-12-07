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

// ---------------------------------------------------------------------------
// TLS wire diagnostics (CONFIG_AIVA_N16R8_TLS_WIRE_DIAG, needs the diag flag above).
// Wraps mbedtls_net_send/recv (linker --wrap, see main/CMakeLists.txt) and logs only while
// EspSsl::Connect is inside its handshake call: record headers, lengths, timing, errno,
// unencrypted alert bytes, the full ClientHello (public) and ServerHello extension ids.
// No other handshake payload, keys or secrets are logged. Behavior of the data path is
// unchanged except a <=100 ms peek pause right after the ClientKeyExchange send.
// ---------------------------------------------------------------------------
#if CONFIG_AIVA_N16R8_TLS_WIRE_DIAG
#include <cstring>
#include <mbedtls/net_sockets.h>
extern "C" {
int __real_mbedtls_net_send(void* ctx, const unsigned char* buf, size_t len);
int __real_mbedtls_net_recv(void* ctx, unsigned char* buf, size_t len);
}
namespace tlsdiag {
namespace wire {
static volatile bool s_active = false;
static TaskHandle_t s_task = nullptr;
static esp_tls_t* s_tls = nullptr;
static void (*s_install)(esp_tls_t*) = nullptr;   // installs the TLSDIAG-T dbg hook
static int64_t s_t0 = 0, s_tprev = 0;             // first wire event, previous wire event
static bool s_first_send = true, s_send_enc = false, s_recv_enc = false, s_cke_peeked = false;
// receive stream record parser
static uint8_t s_hdr[5];
static int s_hdr_n = 0;
static uint32_t s_rec_left = 0;
static bool s_rec_enc = false;
static uint8_t s_rec_type = 0;
static uint8_t s_cap[320];
static uint32_t s_cap_n = 0, s_rec_len = 0;
static bool s_rec_done_logged = true;

static inline bool mine() { return s_active && xTaskGetCurrentTaskHandle() == s_task; }

static inline void begin(esp_tls_t* tls, void (*installer)(esp_tls_t*)) {
    s_tls = tls; s_install = installer; s_task = xTaskGetCurrentTaskHandle();
    s_t0 = s_tprev = 0; s_first_send = true; s_send_enc = s_recv_enc = s_cke_peeked = false;
    s_hdr_n = 0; s_rec_left = 0; s_rec_enc = false; s_cap_n = 0; s_rec_done_logged = true;
    s_active = true;
}
static inline void end() { s_active = false; }

static inline void stamp(int64_t* t, int64_t* d) {
    int64_t n = now_ms();
    if (s_t0 == 0) s_t0 = n;
    *t = n - s_t0; *d = n - (s_tprev ? s_tprev : n); s_tprev = n;
}

static void hexline(const char* tag, const uint8_t* b, size_t n) {
    char line[110];
    for (size_t off = 0; off < n; off += 48) {
        size_t m = n - off < 48 ? n - off : 48, k = 0;
        for (size_t i = 0; i < m; ++i) k += snprintf(line + k, sizeof(line) - k, "%02x", b[off + i]);
        ESP_LOGI(TLSDIAG_TAG, "TLSWIRE %s[%u..%u] %s", tag, (unsigned)off, (unsigned)(off + m), line);
    }
}

// Parse a captured, unencrypted handshake record (5-byte header + start of body).
static void parse_hs(const uint8_t* r, uint32_t have) {
    if (have < 9) return;
    uint8_t ht = r[5];
    uint32_t mlen = ((uint32_t)r[6] << 16) | ((uint32_t)r[7] << 8) | r[8];
    if (ht == 12 && have >= 12 && r[9] == 3) {
        ESP_LOGI(TLSDIAG_TAG, "TLSWIRE ServerKeyExchange: curve_type=named_curve group_id=0x%02x%02x (0x0017=secp256r1 0x0018=secp384r1 0x001d=x25519)", r[10], r[11]);
    } else if (ht == 2 && mlen + 9 <= have) {
        const uint8_t* b = r + 9;
        uint32_t n = mlen;
        if (n < 35) return;
        uint32_t p = 34;                       // version(2)+random(32)
        uint32_t sid = b[p++];
        if (p + sid + 3 > n) return;
        p += sid;
        ESP_LOGI(TLSDIAG_TAG, "TLSWIRE ServerHello: version=%02x%02x sid_len=%u cipher_suite=0x%02x%02x compression=%u msg_len=%u",
                 b[0], b[1], (unsigned)sid, b[p], b[p + 1], b[p + 2], (unsigned)mlen);
        p += 3;
        if (p == n) { ESP_LOGI(TLSDIAG_TAG, "TLSWIRE ServerHello extensions: none"); return; }
        if (p + 2 > n) return;
        uint32_t el = ((uint32_t)b[p] << 8) | b[p + 1];
        p += 2;
        char ext[120];
        size_t k = 0;
        int cnt = 0;
        ext[0] = 0;
        while (p + 4 <= n && cnt < 12 && k < sizeof(ext) - 16) {
            uint32_t id = ((uint32_t)b[p] << 8) | b[p + 1], l = ((uint32_t)b[p + 2] << 8) | b[p + 3];
            k += snprintf(ext + k, sizeof(ext) - k, " %u(len%u)", (unsigned)id, (unsigned)l);
            p += 4 + l;
            ++cnt;
        }
        ESP_LOGI(TLSDIAG_TAG, "TLSWIRE ServerHello extensions (id,len) total_ext_bytes=%u:%s", (unsigned)el, cnt ? ext : " none");
    }
}

static void rec_finish() {
    if (s_rec_enc || s_rec_type != 22 || s_rec_done_logged) { s_rec_done_logged = true; return; }
    s_rec_done_logged = true;
    parse_hs(s_cap, s_cap_n);
}

static void feed_recv(const uint8_t* b, int n, int64_t t) {
    for (int i = 0; i < n; ++i) {
        if (s_rec_left == 0) {
            s_hdr[s_hdr_n++] = b[i];
            if (s_hdr_n == 5) {
                s_hdr_n = 0;
                s_rec_type = s_hdr[0];
                s_rec_len = ((uint32_t)s_hdr[3] << 8) | s_hdr[4];
                s_rec_left = s_rec_len;
                s_rec_enc = s_recv_enc;
                s_rec_done_logged = false;
                memcpy(s_cap, s_hdr, 5);
                s_cap_n = 5;
                ESP_LOGI(TLSDIAG_TAG, "TLSWIRE recv record +%lldms type=%u ver=%02x%02x len=%u %s", (long long)t,
                         s_rec_type, s_hdr[1], s_hdr[2], (unsigned)s_rec_len, s_rec_enc ? "(encrypted)" : "");
                if (s_rec_type == 20 && !s_rec_enc) s_recv_enc = true;   // server CCS: next records encrypted
                if (s_rec_len == 0) rec_finish();
            }
        } else {
            if (s_cap_n < sizeof(s_cap)) s_cap[s_cap_n++] = b[i];
            if (--s_rec_left == 0) {
                if (s_rec_type == 21 && !s_rec_enc && s_rec_len == 2 && s_cap_n >= 7)
                    ESP_LOGW(TLSDIAG_TAG, "TLSWIRE recv ALERT level=%u desc=%u (unencrypted)", s_cap[5], s_cap[6]);
                rec_finish();
            }
        }
    }
}

// Non-destructive probe right after the CKE send and before the CCS send.
static void peek_after_cke(int fd) {
    uint8_t pk[16];
    for (int i = 0; i < 3; ++i) {
        int64_t ts = now_ms();
        errno = 0;
        int n = recv(fd, pk, sizeof(pk), MSG_PEEK | MSG_DONTWAIT);
        int e = errno;
        ESP_LOGW(TLSDIAG_TAG, "TLSWIRE PEEK#%d after CKE send, before CCS send: t=+%lldms n=%d errno=%d (n=0 FIN; n<0 errno 11=EAGAIN nothing pending) first=%02x %02x%02x %02x%02x %02x%02x",
                 i + 1, (long long)(ts - s_t0), n, e, n > 0 ? pk[0] : 0, n > 1 ? pk[1] : 0, n > 2 ? pk[2] : 0,
                 n > 3 ? pk[3] : 0, n > 4 ? pk[4] : 0, n > 5 ? pk[5] : 0, n > 6 ? pk[6] : 0);
        if (n >= 0 || (e != EAGAIN && e != EWOULDBLOCK)) break;   // data, FIN or hard error captured
        if (i < 2) vTaskDelay(pdMS_TO_TICKS(20));
    }
}

}  // namespace wire
}  // namespace tlsdiag

extern "C" int __wrap_mbedtls_net_send(void* ctx, const unsigned char* buf, size_t len) {
    using namespace tlsdiag::wire;
    if (!mine()) return __real_mbedtls_net_send(ctx, buf, len);
    if (s_first_send && s_install) {
        s_first_send = false;
        s_install(s_tls);                      // dbg hook is in place before the ClientHello leaves
        int64_t t0, d0;
        stamp(&t0, &d0);
        ESP_LOGI(TLSDIAG_TAG, "TLSDIAG-T +0ms d=0ms ClientHello send (manual mark; dbg hook installed before first send)");
    }
    int fd = ctx ? *(int*)ctx : -1;
    int64_t t, d;
    stamp(&t, &d);
    errno = 0;
    int ret = __real_mbedtls_net_send(ctx, buf, len);
    int e = errno;
    bool cke = false;
    size_t off = 0;
    int idx = 0;
    while (off + 5 <= len && idx < 4) {   // records in this buffer (normally exactly one)
        uint8_t ty = buf[off];
        size_t rl = ((size_t)buf[off + 3] << 8) | buf[off + 4];
        bool enc = s_send_enc;
        char al[40] = "";
        if (ty == 21 && !enc && off + 7 <= len) snprintf(al, sizeof(al), " ALERT level=%u desc=%u", buf[off + 5], buf[off + 6]);
        unsigned hs = (ty == 22 && !enc && off + 6 <= len) ? buf[off + 5] : 0;
        ESP_LOGI(TLSDIAG_TAG, "TLSWIRE send +%lldms d=%lldms len=%u ret=%d errno=%d rec[%d] hdr=%02x %02x%02x %02x%02x type=%u rec_len=%u hs_type=%u%s%s",
                 (long long)t, (long long)d, (unsigned)len, ret, e, idx, buf[off], buf[off + 1], buf[off + 2], buf[off + 3], buf[off + 4],
                 ty, (unsigned)rl, hs, enc ? " (encrypted)" : "", al);
        if (ty == 22 && !enc && hs == 1 && off + 5 + rl <= len && ret > 0) {
            size_t n = rl + 5 < 512 ? rl + 5 : 512;
            hexline("ClientHello(hex)", buf + off, n);
        }
        if (ty == 22 && !enc && hs == 16) cke = true;
        if (ty == 20 && !enc) s_send_enc = true;
        off += 5 + rl;
        ++idx;
    }
    if (ret > 0 && cke && !s_cke_peeked) {
        s_cke_peeked = true;
        peek_after_cke(fd);
    }
    errno = e;
    return ret;
}

extern "C" int __wrap_mbedtls_net_recv(void* ctx, unsigned char* buf, size_t len) {
    using namespace tlsdiag::wire;
    if (!mine()) return __real_mbedtls_net_recv(ctx, buf, len);
    int64_t tw = tlsdiag::now_ms();
    errno = 0;
    int ret = __real_mbedtls_net_recv(ctx, buf, len);
    int e = errno;
    int64_t t, d;
    stamp(&t, &d);
    ESP_LOGI(TLSDIAG_TAG, "TLSWIRE recv +%lldms d=%lldms req=%u ret=%d errno=%d blocked=%lldms%s", (long long)t, (long long)d,
             (unsigned)len, ret, e, (long long)(tlsdiag::now_ms() - tw),
             ret == 0 ? " (peer FIN/EOF)" : (ret < 0 ? " (error/timeout)" : ""));
    if (ret > 0) feed_recv(buf, ret, t);
    errno = e;
    return ret;
}
#endif  // CONFIG_AIVA_N16R8_TLS_WIRE_DIAG

#endif  // _ESP_SSL_DIAG_H_

#pragma once
#include <cstdint>
#include <cstring>

namespace n16r8 {
// One SNTP slot, one worker. Clock is injected for deterministic host tests.
class TimePolicy {
public:
    enum class Action { None, StartServer, Stop };
    static constexpr uint64_t kAttemptMs = 15000;
    static constexpr uint64_t kRetryMs = 60000;
    static bool ValidUtc(int64_t seconds) { return seconds >= 1704067200LL && seconds < 4102444800LL; }
    static bool AllowsWebsocket(const char* url, int64_t utc) {
        return std::strncmp(url, "wss://", 6) != 0 || ValidUtc(utc);
    }
    static const char* Server(unsigned index) {
        static const char* const names[] = {"time.windows.com", "time.google.com", "time.cloudflare.com"};
        return names[index % 3];
    }
    void OnIp() { connected_ = true; }
    void OnDisconnect() { connected_ = false; }
    unsigned server() const { return server_; }
    Action Poll(uint64_t now, bool valid) {
        if (!connected_ || valid) {
            const bool was_active = active_;
            active_ = false;
            return was_active ? Action::Stop : Action::None;
        }
        if (active_ && now - started_ < kAttemptMs) return Action::None;
        if (active_) {
            active_ = false;
            if (++server_ == 3) { server_ = 0; retry_at_ = now + kRetryMs; return Action::Stop; }
        }
        if (now < retry_at_) return Action::None;
        active_ = true;
        started_ = now;
        return Action::StartServer;
    }
private:
    bool connected_ = false;
    bool active_ = false;
    unsigned server_ = 0;
    uint64_t started_ = 0;
    uint64_t retry_at_ = 0;
};
}

#pragma once

#include <cstring>
#include <memory>
#include <string>
#include <esp_log.h>
#include <wifi_manager.h>
#include "application.h"
#include "assets/lang_config.h"
#include "board.h"
#include "display/lcd_display.h"
#include "lvgl_theme.h"

// Same setup screen and status bar as the N16R8 board, laid out for 240x240:
// its 320-pixel-high text would be cut off here.
class AivaSetupDisplay : public SpiLcdDisplay {
public:
    using SpiLcdDisplay::SpiLcdDisplay;

    ~AivaSetupDisplay() override {
        DisplayLockGuard lock(this);
        if (face_timer_) lv_timer_delete(face_timer_);
        if (face_) lv_obj_delete(face_);
    }

    void SetTheme(Theme* theme) override {
        // Theme assets can release the old font; rebind the local labels under the lock.
        DisplayLockGuard lock(this);
        SpiLcdDisplay::SetTheme(theme);
        overlay_font_ = static_cast<LvglTheme*>(theme)->text_font();
        if (credential_label_)
            lv_obj_set_style_text_font(credential_label_, overlay_font_->font(), 0);
        if (status_label_)
            lv_obj_set_style_text_font(status_label_, overlay_font_->font(), 0);
        if (wifi_name_)
            lv_obj_set_style_text_font(wifi_name_, overlay_font_->font(), 0);
        if (wifi_icon_)
            lv_obj_set_style_text_font(wifi_icon_,
                                       static_cast<LvglTheme*>(theme)->icon_font()->font(), 0);
    }

    // Called once a second: keeps the network name current after a reconnect or a drop.
    void UpdateStatusBar(bool update_all = false) override {
        SpiLcdDisplay::UpdateStatusBar(update_all);
        RefreshWifi();
    }

    bool ShowProvisioningInfo(const char*, const char* message) override {
        if (!setup_ui_called_ || message == nullptr)
            return false;
        DisplayLockGuard lock(this);
        if (face_) lv_obj_add_flag(face_, LV_OBJ_FLAG_HIDDEN);
        if (face_timer_) lv_timer_pause(face_timer_);
        if (provisioning_ == nullptr) {
            overlay_font_ = static_cast<LvglTheme*>(current_theme_)->text_font();
            provisioning_ = lv_obj_create(lv_layer_top());
            lv_obj_set_size(provisioning_, width_, height_);
            lv_obj_set_pos(provisioning_, 0, 0);
            lv_obj_set_style_radius(provisioning_, 0, 0);
            lv_obj_set_style_border_width(provisioning_, 0, 0);
            lv_obj_set_style_bg_color(provisioning_, lv_color_white(), 0);
            lv_obj_set_style_bg_opa(provisioning_, LV_OPA_COVER, 0);
            lv_obj_set_style_pad_all(provisioning_, 8, 0);
            lv_obj_remove_flag(provisioning_, LV_OBJ_FLAG_SCROLLABLE);
            credential_label_ = lv_label_create(provisioning_);
            lv_obj_set_width(credential_label_, width_ - 16);
            lv_obj_set_style_text_font(credential_label_, overlay_font_->font(), 0);
            lv_obj_set_style_text_color(credential_label_, lv_color_black(), 0);
            lv_obj_set_style_text_align(credential_label_, LV_TEXT_ALIGN_LEFT, 0);
            lv_label_set_long_mode(credential_label_, LV_LABEL_LONG_WRAP);
        }
        std::string text(message);
        auto field = [&text](const char* prefix) {
            auto start = text.find(prefix);
            if (start == std::string::npos)
                return std::string();
            start += std::char_traits<char>::length(prefix);
            return text.substr(start, text.find('\n', start) - start);
        };
        const auto readable = std::string("Cấu hình Wi-Fi\nTên mạng:\n") + field("Network: ") +
                              "\nMật khẩu: " + field("Temporary AP password: ") +
                              "\nMở trình duyệt:\n" + field("Open: ");
        lv_label_set_text(credential_label_, readable.c_str());
        lv_obj_remove_flag(provisioning_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_foreground(provisioning_);
        return true;
    }

    void SetStatus(const char* status) override {
        {
            DisplayLockGuard lock(this);
            const bool configuring = Application::GetInstance().GetDeviceState() == kDeviceStateWifiConfiguring;
            if (provisioning_ && !configuring)
                lv_obj_add_flag(provisioning_, LV_OBJ_FLAG_HIDDEN);
            if (setup_ui_called_) {
                UpdateFace(configuring ? nullptr : status);
                if (!status_bar_) {
                    overlay_font_ = static_cast<LvglTheme*>(current_theme_)->text_font();
                    status_bar_ = lv_obj_create(lv_layer_top());
                    lv_obj_set_size(status_bar_, width_, 32);
                    lv_obj_set_pos(status_bar_, 0, 0);
                    lv_obj_set_style_radius(status_bar_, 0, 0);
                    lv_obj_set_style_border_width(status_bar_, 0, 0);
                    lv_obj_set_style_bg_color(status_bar_, lv_color_hex(0x1640a0), 0);
                    lv_obj_set_style_bg_opa(status_bar_, LV_OPA_COVER, 0);
                    lv_obj_set_style_pad_all(status_bar_, 5, 0);
                    lv_obj_remove_flag(status_bar_, LV_OBJ_FLAG_SCROLLABLE);
                    status_label_ = lv_label_create(status_bar_);
                    lv_obj_set_style_text_font(status_label_, overlay_font_->font(), 0);
                    lv_obj_set_style_text_color(status_label_, lv_color_white(), 0);
                }
                const char* readable = status ? status : "Sẵn sàng";
                if (status && std::strcmp(status, Lang::Strings::STANDBY) == 0)
                    readable = "Sẵn sàng - bấm BOOT";
                else if (status && std::strcmp(status, Lang::Strings::CONNECTING) == 0)
                    readable = "Đang kết nối...";
                else if (status && std::strcmp(status, Lang::Strings::LISTENING) == 0)
                    readable = "Đang nghe...";
                else if (status && std::strcmp(status, Lang::Strings::SPEAKING) == 0)
                    readable = "Đang trả lời...";
                lv_label_set_text(status_label_, readable);
                if (!configuring) lv_obj_move_foreground(status_bar_);
            }
        }
        SpiLcdDisplay::SetStatus(status);
        RefreshWifi();
        {
            DisplayLockGuard lock(this);
            if (setup_ui_called_) {
                lv_obj_invalidate(lv_screen_active());
                lv_obj_invalidate(lv_layer_top());
            }
        }
    }

private:
    enum class Pose { Idle, Listening, Thinking, Speaking };
    Pose pose_ = Pose::Idle;
    lv_obj_t* face_ = nullptr;
    lv_obj_t* ears_[2] = {};
    lv_obj_t* eyes_[2] = {};
    lv_obj_t* dots_[3] = {};
    lv_obj_t* mouth_ = nullptr;
    lv_timer_t* face_timer_ = nullptr;
    unsigned frame_ = 0;

    // Network name beside the clock, only on the idle screen.
    void RefreshWifi() {
        const bool idle = Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
        std::string name;
        const char* icon = nullptr;
        if (idle) {
            auto& wifi = WifiManager::GetInstance();
            name = wifi.IsConnected() ? wifi.GetSsid() : "Mất Wi-Fi";
            icon = Board::GetInstance().GetNetworkStateIcon();
        }
        DisplayLockGuard lock(this);
        if (!status_bar_ || !status_label_) return;
        if (!wifi_name_) {
            if (!idle) return;
            wifi_icon_ = lv_label_create(status_bar_);
            lv_obj_set_style_text_font(
                wifi_icon_, static_cast<LvglTheme*>(current_theme_)->icon_font()->font(), 0);
            lv_obj_set_style_text_color(wifi_icon_, lv_color_white(), 0);
            wifi_name_ = lv_label_create(status_bar_);
            lv_obj_set_style_text_font(wifi_name_, overlay_font_->font(), 0);
            lv_obj_set_style_text_color(wifi_name_, lv_color_white(), 0);
            lv_label_set_long_mode(wifi_name_, LV_LABEL_LONG_SCROLL_CIRCULAR);
            lv_label_set_text(wifi_name_, "");
        }
        lv_obj_update_layout(status_bar_);
        const int icon_x = lv_obj_get_width(status_label_) + 14;
        const int name_x = icon_x + 24;
        const int room = lv_obj_get_content_width(status_bar_) - name_x;
        // A long status text leaves no room beside it.
        const bool visible = idle && icon != nullptr && !name.empty() && room >= 60;
        const std::string shown = visible ? name : std::string();
        if (shown != wifi_shown_) {
            wifi_shown_ = shown;
            ESP_LOGI("AivaDisplay", "Status bar Wi-Fi: %s", visible ? shown.c_str() : "hidden");
        }
        if (!visible) {
            lv_obj_add_flag(wifi_icon_, LV_OBJ_FLAG_HIDDEN);
            lv_obj_add_flag(wifi_name_, LV_OBJ_FLAG_HIDDEN);
            return;
        }
        lv_label_set_text(wifi_icon_, icon);
        lv_obj_set_pos(wifi_icon_, icon_x, 0);
        // Setting the same text again would restart the scrolling.
        if (name != lv_label_get_text(wifi_name_))
            lv_label_set_text(wifi_name_, name.c_str());
        lv_obj_set_pos(wifi_name_, name_x, 0);
        lv_obj_set_width(wifi_name_, room);
        lv_obj_remove_flag(wifi_icon_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_remove_flag(wifi_name_, LV_OBJ_FLAG_HIDDEN);
    }

    lv_obj_t* Shape(int color, int x, int y, int w, int h, int radius) {
        auto* shape = lv_obj_create(face_);
        lv_obj_remove_style_all(shape);
        lv_obj_remove_flag(shape, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_remove_flag(shape, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_pos(shape, x, y);
        lv_obj_set_size(shape, w, h);
        lv_obj_set_style_radius(shape, radius, 0);
        lv_obj_set_style_bg_color(shape, lv_color_hex(color), 0);
        lv_obj_set_style_bg_opa(shape, LV_OPA_COVER, 0);
        return shape;
    }

    void UpdateFace(const char* status) {
        const auto matches = [status](const char* value) {
            return status && std::strcmp(status, value) == 0;
        };
        // Idle is the device state: "Server: connected" and similar texts replace the
        // standby status while idle and must not reveal the emoji behind the dog.
        const bool idle = matches(Lang::Strings::STANDBY) ||
            (status && Application::GetInstance().GetDeviceState() == kDeviceStateIdle);
        const bool listening = matches(Lang::Strings::LISTENING) || matches("Đang nghe...");
        const bool thinking = matches("Đang xử lý...");
        const bool speaking = matches(Lang::Strings::SPEAKING) || matches("Đang trả lời...");
        if (!idle && !listening && !thinking && !speaking) {
            if (face_) lv_obj_add_flag(face_, LV_OBJ_FLAG_HIDDEN);
            if (face_timer_) lv_timer_pause(face_timer_);
            return;
        }
        if (!face_) {
            face_ = lv_obj_create(lv_layer_top());
            lv_obj_remove_style_all(face_);
            lv_obj_remove_flag(face_, LV_OBJ_FLAG_SCROLLABLE);
            lv_obj_remove_flag(face_, LV_OBJ_FLAG_CLICKABLE);
            lv_obj_set_size(face_, 176, 142);
            lv_obj_align(face_, LV_ALIGN_CENTER, 0, 0);
            lv_obj_set_style_bg_color(face_, lv_color_hex(0x172743), 0);
            lv_obj_set_style_bg_opa(face_, LV_OPA_COVER, 0);
            lv_obj_set_style_radius(face_, 24, 0);
            ears_[0] = Shape(0x925436, 23, 41, 31, 54, 16);
            ears_[1] = Shape(0x925436, 122, 41, 31, 54, 16);
            Shape(0xeeb176, 45, 28, 86, 91, 40);
            eyes_[0] = Shape(0x291c24, 64, 59, 9, 11, 5);
            eyes_[1] = Shape(0x291c24, 103, 59, 9, 11, 5);
            Shape(0xffdfb1, 65, 76, 46, 33, 15);
            Shape(0x291c24, 81, 77, 14, 9, 5);
            mouth_ = Shape(0x572839, 79, 94, 18, 4, 8);
            for (int i = 0; i < 3; ++i)
                dots_[i] = Shape(0xffdfb1, 133 + 12*i, 25 - 8*i, 7, 7, 4);
            face_timer_ = lv_timer_create([](lv_timer_t* timer) {
                static_cast<AivaSetupDisplay*>(lv_timer_get_user_data(timer))->AnimateFace();
            }, 65, this);
        }
        pose_ = listening ? Pose::Listening : thinking ? Pose::Thinking :
                speaking ? Pose::Speaking : Pose::Idle;
        frame_ = 0;
        lv_obj_remove_flag(face_, LV_OBJ_FLAG_HIDDEN);
        if (face_timer_) lv_timer_resume(face_timer_);
        AnimateFace();
    }

    void AnimateFace() {
        constexpr int sway[] = {0, 2, 4, 2, 0, -2, -4, -2};
        const int shift = pose_ == Pose::Listening ? sway[frame_ % 8] : 0;
        const int ear_y = pose_ == Pose::Listening ? 14 : pose_ == Pose::Thinking ? 51 : 41;
        lv_obj_set_pos(ears_[0], 23 + shift, ear_y + shift);
        lv_obj_set_pos(ears_[1], 122 + shift, ear_y - shift);
        for (auto* eye : eyes_)
            lv_obj_set_height(eye, pose_ == Pose::Thinking || frame_ % 53 == 52 ? 4 : 11);
        for (unsigned i = 0; i < 3; ++i) {
            if (pose_ == Pose::Thinking && i <= (frame_ / 4) % 3)
                lv_obj_remove_flag(dots_[i], LV_OBJ_FLAG_HIDDEN);
            else
                lv_obj_add_flag(dots_[i], LV_OBJ_FLAG_HIDDEN);
        }
        const int level = pose_ == Pose::Speaking ?
            Application::GetInstance().GetAudioService().PlaybackLevel() : 0;
        lv_obj_set_height(mouth_, 4 + (level > 12000 ? 13 : level / 1000));
        ++frame_;
    }

    std::shared_ptr<LvglFont> overlay_font_;
    lv_obj_t* provisioning_ = nullptr;
    lv_obj_t* credential_label_ = nullptr;
    lv_obj_t* status_bar_ = nullptr;
    lv_obj_t* status_label_ = nullptr;
    lv_obj_t* wifi_icon_ = nullptr;
    lv_obj_t* wifi_name_ = nullptr;
    std::string wifi_shown_;
};

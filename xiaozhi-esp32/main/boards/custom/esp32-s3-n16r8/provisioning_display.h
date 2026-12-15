#pragma once

#include <string>
#include <cstring>
#include "assets/lang_config.h"
#include "display/lcd_display.h"
#include "lvgl_theme.h"

// The 240x320 board needs a dedicated layout for long provisioning credentials.
class N16R8Display : public SpiLcdDisplay {
public:
    using SpiLcdDisplay::SpiLcdDisplay;

    void SetTheme(Theme* theme) override {
        // Theme assets can replace and release the old font. Rebind every
        // board-local label while LVGL is locked before it can render again.
        DisplayLockGuard lock(this);
        SpiLcdDisplay::SetTheme(theme);
        auto* font = static_cast<LvglTheme*>(theme)->text_font()->font();
        if (credential_label_)
            lv_obj_set_style_text_font(credential_label_, font, 0);
        if (status_label_)
            lv_obj_set_style_text_font(status_label_, font, 0);
        overlay_font_ = static_cast<LvglTheme*>(theme)->text_font();
    }

    bool ShowProvisioningInfo(const char*, const char* message) override {
        if (!setup_ui_called_ || message == nullptr)
            return false;
        DisplayLockGuard lock(this);
        if (provisioning_ == nullptr) {
            overlay_font_ = static_cast<LvglTheme*>(current_theme_)->text_font();
            provisioning_ = lv_obj_create(lv_layer_top());
            lv_obj_set_size(provisioning_, width_, height_);
            lv_obj_set_pos(provisioning_, 0, 0);
            lv_obj_set_style_radius(provisioning_, 0, 0);
            lv_obj_set_style_border_width(provisioning_, 0, 0);
            lv_obj_set_style_bg_color(provisioning_, lv_color_white(), 0);
            lv_obj_set_style_bg_opa(provisioning_, LV_OPA_COVER, 0);
            lv_obj_set_style_pad_all(provisioning_, 10, 0);
            lv_obj_remove_flag(provisioning_, LV_OBJ_FLAG_SCROLLABLE);
            credential_label_ = lv_label_create(provisioning_);
            lv_obj_set_width(credential_label_, width_ - 20);
            lv_obj_set_style_text_font(credential_label_, static_cast<LvglTheme*>(current_theme_)->text_font()->font(), 0);
            lv_obj_set_style_text_color(credential_label_, lv_color_black(), 0);
            lv_obj_set_style_text_align(credential_label_, LV_TEXT_ALIGN_LEFT, 0);
            lv_obj_set_style_text_line_space(credential_label_, 4, 0);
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
        const auto password = field("Temporary AP password: ");
        const auto readable = std::string("Cấu hình Wi-Fi\n\nTên mạng:\n") + field("Network: ") +
                              "\n\nMật khẩu:\n" + password + "\n\nMở trình duyệt:\n" +
                              field("Open: ");
        lv_label_set_text(credential_label_, readable.c_str());
        lv_obj_remove_flag(provisioning_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_foreground(provisioning_);
        return true;
    }

    void SetStatus(const char* status) override {
        {
            DisplayLockGuard lock(this);
            if (provisioning_)
                lv_obj_add_flag(provisioning_, LV_OBJ_FLAG_HIDDEN);
            if (setup_ui_called_) {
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
                    lv_obj_set_style_text_font(status_label_, static_cast<LvglTheme*>(current_theme_)->text_font()->font(), 0);
                    lv_obj_set_style_text_color(status_label_, lv_color_white(), 0);
                }
                const char* readable = status ? status : "Sẵn sàng";
                if (status && std::strcmp(status, Lang::Strings::STANDBY) == 0)
                    readable = "Sẵn sàng - bấm BOOT";
                if (status && std::strcmp(status, Lang::Strings::CONNECTING) == 0)
                    readable = "Đang kết nối...";
                else if (status && std::strcmp(status, Lang::Strings::LISTENING) == 0)
                    readable = "Đang nghe...";
                else if (status && (std::strcmp(status, Lang::Strings::SPEAKING) == 0 ||
                                    std::strcmp(status, "Đang trả lời...") == 0))
                    readable = "Đang trả lời...";
                lv_label_set_text(status_label_, readable);
                lv_obj_move_foreground(status_bar_);
            }
        }
        SpiLcdDisplay::SetStatus(status);
        {
            DisplayLockGuard lock(this);
            if (setup_ui_called_) {
                lv_obj_invalidate(lv_screen_active());
                lv_obj_invalidate(lv_layer_top());
            }
        }
    }

private:
    std::shared_ptr<LvglFont> overlay_font_;
    lv_obj_t* provisioning_ = nullptr;
    lv_obj_t* credential_label_ = nullptr;
    lv_obj_t* status_bar_ = nullptr;
    lv_obj_t* status_label_ = nullptr;
};

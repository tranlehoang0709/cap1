#pragma once
// Same physical UART provisioning pattern as the existing ST7789 developer console.
// Only compiled into the explicitly selected N16R8 development board.
#include <cstdio>
#include "wifi_board.h"
#include "assets/lang_config.h"
#include <sstream>
#include <algorithm>
#include <esp_system.h>
#include <mbedtls/platform_util.h>
#include "settings.h"
#include "application.h"

inline void N16R8UsbProvision() {
    xTaskCreate([](void*) {
        std::string command;
        command.reserve(512);
        bool overflow=false;
        while(true) {
            int value=std::getchar();
            if(value==EOF){std::clearerr(stdin);vTaskDelay(pdMS_TO_TICKS(20));continue;}
            if(value!='\n' && value!='\r') {
                if(value>=32 && value<=126){if(command.size()<512)command.push_back(static_cast<char>(value));else overflow=true;}
                continue;
            }
            if(!overflow && !command.empty()) {
                auto& app=Application::GetInstance();
                const auto state=app.GetDeviceState();
                const bool idle=state==kDeviceStateIdle || state==kDeviceStateActivating || state==kDeviceStateWifiConfiguring;
                std::istringstream input(command);
                std::string verb,first,second,extra;
                input>>verb>>first>>second;
                if(verb=="proof" && idle) {
                    bool valid=!first.empty() && first.size()<=128 && second.size()>=43 && second.size()<=128;
                    for(unsigned char c:second)valid=valid && (std::isalnum(c)||c=='-'||c=='_');
                    if(valid && !(input>>extra)) {
                        {Settings device("device",true);device.SetString("uid",first);device.SetString("credential",second);}
                        ESP_LOGI("N16R8","N16R8_PROOF_SAVED");
                    } else ESP_LOGW("N16R8","N16R8_PROOF_INVALID");
                } else if(verb=="ws" && idle) {
                    bool valid=first.rfind("wss://",0)==0 && first.size()<=256 && first.find_first_of("@?#")==std::string::npos;
                    // Optional bearer token: 43..128 printable ASCII, no whitespace. Omitted => keep stored token.
                    const bool has_token=!second.empty();
                    if(has_token) {
                        valid=valid && second.size()>=43 && second.size()<=128;
                        for(unsigned char c:second)valid=valid && c>32 && c<127;
                    }
                    if(valid && (input>>extra))valid=false;
#if CONFIG_AIVA_LAN_BOOTSTRAP
                    // Authenticated mode: Device-Uid/Credential replace the development token.
                    const auto path_start=first.find('/',6);
                    valid=valid && !has_token && path_start!=std::string::npos && first.substr(path_start)=="/ws/robot";
#endif
                    if(valid) {
                        {Settings connection("websocket",true);connection.SetString("url",first);if(has_token)connection.SetString("token",second);connection.SetInt("version",1);}
#if CONFIG_AIVA_LAN_BOOTSTRAP
                        {Settings connection("websocket",true);connection.SetString("token","");}
                        {Settings wifi("wifi",true);wifi.SetString("ota_url","https"+first.substr(3,path_start-3)+"/xiaozhi/ota/");}
#endif
                        ESP_LOGI("N16R8","N16R8_ENDPOINT_SAVED");
                    } else ESP_LOGW("N16R8","N16R8_ENDPOINT_INVALID");
                } else if(verb=="record" && first.empty()) {
                    app.Schedule([](){auto& a=Application::GetInstance();if(a.GetDeviceState()==kDeviceStateIdle)a.StartListening();});
                } else if(verb=="tone" && first.empty() && idle) {
                    // Speaker test through the normal playback path: a direct codec write blocks
                    // forever when the audio power timer has switched the output off.
                    app.Schedule([](){
                        ESP_LOGI("N16R8","TONE_PLAY volume=%d",Board::GetInstance().GetAudioCodec()->output_volume());
                        Application::GetInstance().PlaySound(Lang::Sounds::OGG_SUCCESS);
                    });
                } else if(verb=="stop" && first.empty()) {
                    app.Schedule([](){auto& a=Application::GetInstance();if(a.GetDeviceState()==kDeviceStateListening)a.StopListening();});
                } else if(verb=="wifi" && first.empty()) {
                    app.Schedule([](){static_cast<WifiBoard&>(Board::GetInstance()).EnterWifiConfigMode();});
                } else if(verb=="status" && first.empty()) {
                    Settings connection("websocket",false),device("device",false);
                    const bool configured=!connection.GetString("url").empty() && !device.GetString("uid").empty() && !device.GetString("credential").empty();
                    ESP_LOGI("N16R8","N16R8_STATUS state=%d ws_configured=%d",static_cast<int>(state),configured?1:0);
                } else if(verb=="reboot" && first.empty() && idle) {
                    esp_restart();
                }
                if(!second.empty())mbedtls_platform_zeroize(second.data(),second.size());
            }
            if(!command.empty())mbedtls_platform_zeroize(command.data(),command.size());
            command.clear();overflow=false;
        }
    },"n16r8_usb",4096,nullptr,3,nullptr);
    ESP_LOGI("N16R8","N16R8_USB_READY");
}

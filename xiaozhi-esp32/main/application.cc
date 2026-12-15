#include "application.h"
#include <utility>
#include "assets.h"
#include "assets/lang_config.h"
#include "audio_codec.h"
#include "board.h"
#include "display.h"
#include "mcp_server.h"
#include "mqtt_protocol.h"
#include "settings.h"
#include "system_info.h"
#include "text_glyph_payload.h"
#include "websocket_protocol.h"

#include <driver/gpio.h>
#include <esp_log.h>
#include <arpa/inet.h>
#include <cJSON.h>
#include <cstring>
#include <limits>

#define TAG "Application"

#if CONFIG_AIVA_LAN_BOOTSTRAP
// Quiet time after speech that ends a LAN turn; the server uses the same 3 s.
static constexpr int64_t kLanEndOfSpeechUs = 3000000;
#endif

Application::Application() : notify_player_(audio_service_) {
    event_group_ = xEventGroupCreate();

#if CONFIG_USE_DEVICE_AEC && CONFIG_USE_SERVER_AEC
#error "CONFIG_USE_DEVICE_AEC and CONFIG_USE_SERVER_AEC cannot be enabled at the same time"
#elif CONFIG_USE_DEVICE_AEC
    aec_mode_ = kAecOnDeviceSide;
#elif CONFIG_USE_SERVER_AEC
    aec_mode_ = kAecOnServerSide;
#else
    aec_mode_ = kAecOff;
#endif

    esp_timer_create_args_t clock_timer_args = {.callback =
                                                    [](void* arg) {
                                                        Application* app = (Application*)arg;
                                                        xEventGroupSetBits(app->event_group_,
                                                                           MAIN_EVENT_CLOCK_TICK);
                                                    },
                                                .arg = this,
                                                .dispatch_method = ESP_TIMER_TASK,
                                                .name = "clock_timer",
                                                .skip_unhandled_events = true};
    esp_timer_create(&clock_timer_args, &clock_timer_handle_);

#if CONFIG_AIVA_LAN_BOOTSTRAP
    esp_timer_create_args_t vad_timer_args = {
        .callback = [](void* arg) {
            auto* app = static_cast<Application*>(arg);
            xEventGroupSetBits(app->event_group_, MAIN_EVENT_VAD_SILENCE_TIMEOUT);
            ESP_LOGI(TAG, "LAN_VAD timer_expire at_us=%lld", static_cast<long long>(esp_timer_get_time()));
        },
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = "lan_vad_silence",
        .skip_unhandled_events = true,
    };
    esp_timer_create(&vad_timer_args, &lan_vad_silence_timer_);
#endif
}

Application::~Application() {
    notify_player_.Stop();
    if (clock_timer_handle_ != nullptr) {
        esp_timer_stop(clock_timer_handle_);
        esp_timer_delete(clock_timer_handle_);
    }
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (lan_vad_silence_timer_ != nullptr) {
        const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
        ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=destroy result=%d", static_cast<int>(timer_stop));
        esp_timer_delete(lan_vad_silence_timer_);
    }
#endif
    vEventGroupDelete(event_group_);
}

bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }

void Application::Initialize() {
    auto& board = Board::GetInstance();
    SetDeviceState(kDeviceStateStarting);

    // Setup the display
    auto display = board.GetDisplay();
    display->SetupUI();
    // Print board name/version info
    display->SetChatMessage("system", SystemInfo::GetUserAgent().c_str());

    // Setup the audio service
    auto codec = board.GetAudioCodec();
    audio_service_.Initialize(codec);
    audio_service_.Start();

    AudioServiceCallbacks callbacks;
    callbacks.on_send_queue_available = [this]() {
        xEventGroupSetBits(event_group_, MAIN_EVENT_SEND_AUDIO);
    };
    callbacks.on_wake_word_detected = [this](const std::string& wake_word) {
        ESP_LOGI(TAG, "Wake callback received: word=%s state=%d", wake_word.c_str(), (int)GetDeviceState());
        xEventGroupSetBits(event_group_, MAIN_EVENT_WAKE_WORD_DETECTED);
    };
    callbacks.on_vad_change = [this](bool speaking) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (speaking) {
            lan_vad_speech_seen_.store(true);
            lan_vad_silence_since_us_.store(0);
            if (lan_vad_silence_timer_ != nullptr) {
                const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
                ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=speech result=%d", static_cast<int>(timer_stop));
            }
        } else if (lan_vad_speech_seen_.load()) {
            lan_vad_silence_since_us_.store(esp_timer_get_time());
            if (lan_vad_silence_timer_ != nullptr) {
                const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
                const auto timer_start = esp_timer_start_once(lan_vad_silence_timer_, kLanEndOfSpeechUs);
                ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=silence_reset result=%d", static_cast<int>(timer_stop));
                ESP_LOGI(TAG, "LAN_VAD timer_start delay_us=%lld result=%d", static_cast<long long>(kLanEndOfSpeechUs), static_cast<int>(timer_start));
            }
        }
#endif
        xEventGroupSetBits(event_group_, MAIN_EVENT_VAD_CHANGE);
#if CONFIG_AIVA_LAN_BOOTSTRAP
        ESP_LOGI(TAG, "LAN_VAD transition=%s seen=%d silence_since_us=%lld", speaking ? "speech" : "silence", lan_vad_speech_seen_.load(), static_cast<long long>(lan_vad_silence_since_us_.load()));
#endif
    };
    callbacks.on_playback_drained = [this]() {
        xEventGroupSetBits(event_group_, MAIN_EVENT_PLAYBACK_DRAINED);
    };
    callbacks.on_playback_progress = [this](uint32_t playback_id, uint32_t media_position_ms) {
        notify_player_.OnPlaybackProgress(playback_id, media_position_ms);
    };
    callbacks.on_playback_output = [this](uint32_t id, bool success) {
        if (notify_player_.IsActive(id)) {
            notify_player_.OnPlaybackOutput(id, success);
            return;
        }
        voice_playback_.Played(id, success);
        // Output accounting is polled by the clock and actual drain event.
        // Waking the main loop for every frame competes with audio output.
    };
    audio_service_.SetCallbacks(callbacks);

    // Add state change listeners
    state_machine_.AddStateChangeListener([this](DeviceState old_state, DeviceState new_state) {
        xEventGroupSetBits(event_group_, MAIN_EVENT_STATE_CHANGED);
    });

    // Start the clock timer to update the status bar
    esp_timer_start_periodic(clock_timer_handle_, 1000000);

    // Add MCP common tools (only once during initialization)
    auto& mcp_server = McpServer::GetInstance();
    mcp_server.AddCommonTools();
    mcp_server.AddUserOnlyTools();

    // Set network event callback for UI updates and network state handling
    board.SetNetworkEventCallback([this](NetworkEvent event, const std::string& data) {
        auto display = Board::GetInstance().GetDisplay();

        switch (event) {
            case NetworkEvent::Scanning:
                display->ShowNotification(Lang::Strings::SCANNING_WIFI, 30000);
                xEventGroupSetBits(event_group_, MAIN_EVENT_NETWORK_DISCONNECTED);
                break;
            case NetworkEvent::Connecting: {
                if (data.empty()) {
                    // Cellular network - registering without carrier info yet
                    display->SetStatus(Lang::Strings::REGISTERING_NETWORK);
                } else {
                    // WiFi or cellular with carrier info
                    std::string msg = Lang::Strings::CONNECT_TO;
                    msg += data;
                    msg += "...";
                    display->ShowNotification(msg.c_str(), 30000);
                }
                break;
            }
            case NetworkEvent::Connected: {
                std::string msg = Lang::Strings::CONNECTED_TO;
                msg += data;
                display->ShowNotification(msg.c_str(), 30000);
                xEventGroupSetBits(event_group_, MAIN_EVENT_NETWORK_CONNECTED);
                break;
            }
            case NetworkEvent::Disconnected:
                xEventGroupSetBits(event_group_, MAIN_EVENT_NETWORK_DISCONNECTED);
                break;
            case NetworkEvent::WifiConfigModeEnter:
                // WiFi config mode enter is handled by WifiBoard internally
                break;
            case NetworkEvent::WifiConfigModeExit:
                // WiFi config mode exit is handled by WifiBoard internally
                break;
            // Cellular modem specific events
            case NetworkEvent::ModemDetecting:
                display->SetStatus(Lang::Strings::DETECTING_MODULE);
                break;
            case NetworkEvent::ModemErrorNoSim:
                Alert(Lang::Strings::ERROR, Lang::Strings::PIN_ERROR, "warning",
                      Lang::Sounds::OGG_ERR_PIN);
                break;
            case NetworkEvent::ModemErrorRegDenied:
                Alert(Lang::Strings::ERROR, Lang::Strings::REG_ERROR, "warning",
                      Lang::Sounds::OGG_ERR_REG);
                break;
            case NetworkEvent::ModemErrorInitFailed:
                Alert(Lang::Strings::ERROR, Lang::Strings::MODEM_INIT_ERROR, "warning",
                      Lang::Sounds::OGG_EXCLAMATION);
                break;
            case NetworkEvent::ModemErrorTimeout:
                display->SetStatus(Lang::Strings::REGISTERING_NETWORK);
                break;
        }
    });

    // Start network asynchronously
    board.StartNetwork();

    // Update the status bar immediately to show the network state
    display->UpdateStatusBar(true);
}

void Application::Run() {
    // Set the priority of the main task to 10
    vTaskPrioritySet(nullptr, 10);

    const EventBits_t ALL_EVENTS =
        MAIN_EVENT_SCHEDULE | MAIN_EVENT_SEND_AUDIO | MAIN_EVENT_WAKE_WORD_DETECTED |
        MAIN_EVENT_VAD_CHANGE | MAIN_EVENT_CLOCK_TICK | MAIN_EVENT_ERROR |
        MAIN_EVENT_NETWORK_CONNECTED | MAIN_EVENT_NETWORK_DISCONNECTED | MAIN_EVENT_TOGGLE_CHAT |
        MAIN_EVENT_START_LISTENING | MAIN_EVENT_STOP_LISTENING | MAIN_EVENT_ACTIVATION_DONE |
        MAIN_EVENT_STATE_CHANGED | MAIN_EVENT_PLAYBACK_DRAINED |
        MAIN_EVENT_VAD_SILENCE_TIMEOUT;

    while (true) {
        auto bits = xEventGroupWaitBits(event_group_, ALL_EVENTS, pdTRUE, pdFALSE, portMAX_DELAY);

        if (bits & MAIN_EVENT_ERROR) {
            boot_health_ready_ = false;
            boot_health_ticks_ = 0;
#if CONFIG_AIVA_LAN_BOOTSTRAP
            lan_mic_admission_pending_ = false;
            active_server_turn_id_.clear();
            if (lan_network_ready_) {
                const auto delay = lan_retry_delay_seconds_;
                lan_next_action_us_ = esp_timer_get_time() +
                                      static_cast<int64_t>(delay) * 1000000LL;
                lan_retry_delay_seconds_ = delay >= 30 ? 60 : delay * 2;
                Board::GetInstance().GetDisplay()->SetStatus("Server: disconnected");
                ESP_LOGW(TAG, "LAN server reconnect scheduled in %u seconds", delay);
            }
#endif
            if (GetDeviceState() == kDeviceStateNotifying) {
                StopNotification();
            }
            SetDeviceState(kDeviceStateIdle);
            Alert(Lang::Strings::ERROR, last_error_message_.c_str(), "cancel",
                  Lang::Sounds::OGG_EXCLAMATION);
        }

        if (bits & MAIN_EVENT_NETWORK_CONNECTED) {
            HandleNetworkConnectedEvent();
        }

        if (bits & MAIN_EVENT_NETWORK_DISCONNECTED) {
            HandleNetworkDisconnectedEvent();
        }

        if (bits & MAIN_EVENT_ACTIVATION_DONE) {
            HandleActivationDoneEvent();
        }

        if (bits & MAIN_EVENT_STATE_CHANGED) {
            HandleStateChangedEvent();
        }

        if (bits & MAIN_EVENT_PLAYBACK_DRAINED) {
            CheckVoicePlayback();
            if (notification_attempt_.empty() && audio_service_.IsPlaybackIdle()) {
                notify_player_.OnPlaybackDrained();
            }
            // Deferred listening start (auto mode): the playback queue has
            // drained, so it is now safe to enable voice processing.
            if (pending_listening_start_ && GetDeviceState() == kDeviceStateListening &&
                audio_service_.IsPlaybackIdle()) {
                pending_listening_start_ = false;
                StartListeningAudio();
            }
        }

        if (bits & MAIN_EVENT_TOGGLE_CHAT) {
            HandleToggleChatEvent();
        }

        if (bits & MAIN_EVENT_START_LISTENING) {
            HandleStartListeningEvent();
        }

        if (bits & MAIN_EVENT_STOP_LISTENING) {
            HandleStopListeningEvent();
        }

        if (bits & MAIN_EVENT_SEND_AUDIO) {
            while (auto packet = audio_service_.PopPacketFromSendQueue()) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
                if (protocol_ && protocol_->HasHalfDuplexPlayback() && lan_audio_capture_pending_) {
                    if (lan_pending_audio_.size() >= MAX_SEND_PACKETS_IN_QUEUE) {
                        lan_audio_buffer_overflow_ = true;
                        lan_pending_audio_.clear();
                    } else if (!lan_audio_buffer_overflow_) {
                        lan_pending_audio_.push_back(std::move(packet));
                    }
                    continue;
                }
#endif
                if (protocol_ && protocol_->HasHalfDuplexPlayback() &&
                    GetDeviceState() != kDeviceStateListening)
                    continue;
                if (protocol_ && !protocol_->SendAudio(std::move(packet))) {
                    // Drop the remaining packets. Leaving them in the queue would
                    // stall the Opus codec task (it waits for queue space), which in
                    // turn deadlocks the whole audio input pipeline, as no new
                    // MAIN_EVENT_SEND_AUDIO event would ever be triggered again.
                    while (audio_service_.PopPacketFromSendQueue())
                        ;
                    break;
                }
#if CONFIG_AIVA_LAN_BOOTSTRAP
                if (protocol_ && protocol_->HasHalfDuplexPlayback())
                    ++lan_audio_packets_sent_;
#endif
            }
        }

        if (bits & MAIN_EVENT_WAKE_WORD_DETECTED) {
            ESP_LOGI(TAG, "MAIN_EVENT_WAKE_WORD_DETECTED handled state=%d", (int)GetDeviceState());
            HandleWakeWordDetectedEvent();
        }

        if (bits & MAIN_EVENT_VAD_CHANGE) {
            if (GetDeviceState() == kDeviceStateListening) {
                auto led = Board::GetInstance().GetLed();
                led->OnStateChanged();
            }
        }

#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (bits & MAIN_EVENT_VAD_SILENCE_TIMEOUT) {
            HandleLanVadSilenceTimeout();
        }
#endif

        if (bits & MAIN_EVENT_SCHEDULE) {
            std::unique_lock<std::mutex> lock(mutex_);
            auto tasks = std::move(main_tasks_);
            lock.unlock();
            for (auto& task : tasks) {
                task();
            }
        }

        if (bits & MAIN_EVENT_CLOCK_TICK) {
            // Require 30 consecutive responsive main-loop ticks after successful
            // bootstrap/protocol setup. Disconnect/error resets this boot checkpoint.
            if (boot_health_ready_ && boot_health_network_ && protocol_ &&
                GetDeviceState() == kDeviceStateIdle) {
                if (++boot_health_ticks_ == 30) {
                    Ota health;
                    health.MarkCurrentVersionValid();
                }
            } else {
                boot_health_ticks_ = 0;
            }
#if CONFIG_AIVA_LAN_BOOTSTRAP
            const auto now = esp_timer_get_time();
            if (lan_network_ready_ && activation_task_handle_ == nullptr && now >= lan_next_action_us_) {
                if (protocol_ && protocol_->IsAudioChannelOpened()) {
                    protocol_->SendDeviceHeartbeat();
                    lan_next_action_us_ = now + 15000000LL;
                } else if (GetDeviceState() == kDeviceStateIdle) {
                    // Re-enter bootstrap on the existing activation worker;
                    // never block the main loop with DNS/connect/hello waits.
                    Board::GetInstance().GetDisplay()->SetStatus("Server: connecting");
                    HandleNetworkConnectedEvent();
                }
            }
#endif
            CheckVoicePlayback();
            clock_ticks_++;
            auto display = Board::GetInstance().GetDisplay();
            display->UpdateStatusBar();

            // Print debug info every 10 seconds
            if (clock_ticks_ % 10 == 0) {
                SystemInfo::PrintHeapStats();
                // SystemInfo::PrintTaskList();
                // SystemInfo::PrintTaskCpuUsage(pdMS_TO_TICKS(1000));
            }
        }
    }
}

void Application::HandleNetworkConnectedEvent() {
    boot_health_network_ = true;
    ESP_LOGI(TAG, "Network connected");
#if CONFIG_AIVA_LAN_BOOTSTRAP
    lan_network_ready_ = true;
#endif
    auto state = GetDeviceState();

    bool activate = state == kDeviceStateStarting || state == kDeviceStateWifiConfiguring;
#if CONFIG_AIVA_LAN_BOOTSTRAP
    activate = activate ||
               (state == kDeviceStateIdle && (!protocol_ || !protocol_->IsAudioChannelOpened()));
#endif
    if (activate) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        Board::GetInstance().GetDisplay()->SetStatus("Server: connecting");
#endif
        // Network is ready, start activation
        if (activation_task_handle_ != nullptr) {
            ESP_LOGW(TAG, "Activation task already running");
            return;
        }
        SetDeviceState(kDeviceStateActivating);

        xTaskCreate(
            [](void* arg) {
                Application* app = static_cast<Application*>(arg);
                app->ActivationTask();
                app->activation_task_handle_ = nullptr;
                vTaskDelete(NULL);
            },
            "activation", 4096 * 2, this, 2, &activation_task_handle_);
    }

    // Update the status bar immediately to show the network state
    auto display = Board::GetInstance().GetDisplay();
    display->UpdateStatusBar(true);
}

void Application::HandleNetworkDisconnectedEvent() {
    boot_health_network_ = false;
    boot_health_ticks_ = 0;
#if CONFIG_AIVA_LAN_BOOTSTRAP
    lan_network_ready_ = false;
    active_server_turn_id_.clear();
    lan_mic_admission_pending_ = false;
#endif
    // Close current conversation when network disconnected
    auto state = GetDeviceState();
    if (state == kDeviceStateNotifying) {
        StopNotification();
    }
    if (protocol_ && (state == kDeviceStateConnecting || state == kDeviceStateListening ||
        state == kDeviceStateSpeaking
#if CONFIG_AIVA_LAN_BOOTSTRAP
        || protocol_->IsAudioChannelOpened()
#endif
        )) {
        ESP_LOGI(TAG, "Closing audio channel due to network disconnection");
        protocol_->CloseAudioChannel();
    }

    // Update the status bar immediately to show the network state
    auto display = Board::GetInstance().GetDisplay();
    display->UpdateStatusBar(true);
}

void Application::HandleActivationDoneEvent() {
    ESP_LOGI(TAG, "Activation done");

    SystemInfo::PrintHeapStats();
    SetDeviceState(kDeviceStateIdle);

    boot_health_ready_ = protocol_ != nullptr;
#if CONFIG_AIVA_LAN_BOOTSTRAP
    lan_retry_delay_seconds_ = 5;
    lan_next_action_us_ = esp_timer_get_time() + 15000000LL;
    Board::GetInstance().GetDisplay()->SetStatus("Server: connected");
#endif

    has_server_time_ = ota_->HasServerTime();

    auto display = Board::GetInstance().GetDisplay();
    std::string message = std::string(Lang::Strings::VERSION) + ota_->GetCurrentVersion();
    display->ShowNotification(message.c_str());
    display->SetChatMessage("system", "");

    // Release OTA object after activation is complete
    ota_.reset();
    auto& board = Board::GetInstance();
    board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);

    Schedule([this]() {
        // Play the success sound to indicate the device is ready
        audio_service_.PlaySound(Lang::Sounds::OGG_SUCCESS);
    });
}

void Application::ActivationTask() {
    // Create OTA object for activation process
    ota_ = std::make_unique<Ota>();
#if CONFIG_AIVA_LAN_BOOTSTRAP
    // The public edge closes slow handshakes; leave modem sleep before the first request.
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
#endif

    // Explicit local development never contacts activation/OTA services.
#if !CONFIG_AIVA_DEV_VOICE || CONFIG_AIVA_LAN_BOOTSTRAP
    CheckAssetsVersion();
    CheckNewVersion();
#endif

    // Initialize the protocol
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (!ota_->HasWebsocketConfig()) {
        last_error_message_ = Lang::Strings::SERVER_NOT_CONNECTED;
        xEventGroupSetBits(event_group_, MAIN_EVENT_ERROR);
        return;
    }
#endif
    const bool started = InitializeProtocol();
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (!started) {
        last_error_message_ = Lang::Strings::SERVER_NOT_CONNECTED;
        xEventGroupSetBits(event_group_, MAIN_EVENT_ERROR);
        return;
    }
#else
    (void)started;
#endif

    // Signal completion to main loop
    xEventGroupSetBits(event_group_, MAIN_EVENT_ACTIVATION_DONE);
}

void Application::CheckAssetsVersion() {
    // Only allow CheckAssetsVersion to be called once
    if (assets_version_checked_) {
        return;
    }
    assets_version_checked_ = true;

    auto& board = Board::GetInstance();
    auto display = board.GetDisplay();
    auto& assets = Assets::GetInstance();

    if (!assets.partition_valid()) {
        ESP_LOGW(TAG, "Assets partition is disabled for board %s", BOARD_NAME);
        return;
    }

    Settings settings("assets", true);
    // Check if there is a new assets need to be downloaded
    std::string download_url = settings.GetString("download_url");

    if (!download_url.empty()) {
        settings.EraseKey("download_url");

        char message[256];
        snprintf(message, sizeof(message), Lang::Strings::FOUND_NEW_ASSETS, download_url.c_str());
        Alert(Lang::Strings::LOADING_ASSETS, message, "cloud_download", Lang::Sounds::OGG_UPGRADE);

        // Wait for the audio service to be idle for 3 seconds
        vTaskDelay(pdMS_TO_TICKS(3000));
        SetDeviceState(kDeviceStateUpgrading);
        board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
        display->SetChatMessage("system", Lang::Strings::PLEASE_WAIT);

        bool success =
            assets.Download(download_url, [this, display](int progress, size_t speed) -> void {
                char buffer[32];
                snprintf(buffer, sizeof(buffer), "%d%% %uKB/s", progress, speed / 1024);
                Schedule([display, message = std::string(buffer)]() {
                    display->SetChatMessage("system", message.c_str());
                });
            });

        board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
        vTaskDelay(pdMS_TO_TICKS(1000));

        if (!success) {
            Alert(Lang::Strings::ERROR, Lang::Strings::DOWNLOAD_ASSETS_FAILED, "cancel",
                  Lang::Sounds::OGG_EXCLAMATION);
            vTaskDelay(pdMS_TO_TICKS(2000));
            SetDeviceState(kDeviceStateActivating);
            return;
        }
    }

    // Apply assets
    assets.Apply();
    display->SetChatMessage("system", "");
    display->SetEmotion("robot_2");
}

void Application::CheckNewVersion() {
    const int MAX_RETRY = 10;
    int retry_count = 0;
    int retry_delay = 10;  // Initial retry delay in seconds

    auto& board = Board::GetInstance();
    while (true) {
        auto display = board.GetDisplay();
        display->SetStatus(Lang::Strings::CHECKING_NEW_VERSION);

        esp_err_t err = ota_->CheckVersion();
        if (err != ESP_OK) {
            retry_count++;
            if (retry_count >= MAX_RETRY) {
                ESP_LOGE(TAG, "Too many retries, exit version check");
                return;
            }

            char error_message[128];
            int error_message_length =
                snprintf(error_message, sizeof(error_message), "code=%d, url=%s", err,
                         ota_->GetCheckVersionUrl().c_str());
            if (error_message_length < 0 ||
                error_message_length >= static_cast<int>(sizeof(error_message))) {
                snprintf(error_message, sizeof(error_message), "code=%d", err);
            }

            char buffer[320];
            int alert_message_length =
                snprintf(buffer, sizeof(buffer), Lang::Strings::CHECK_NEW_VERSION_FAILED,
                         retry_delay, error_message);
            if (alert_message_length < 0 ||
                alert_message_length >= static_cast<int>(sizeof(buffer))) {
                snprintf(buffer, sizeof(buffer), "code=%d", err);
            }
            Alert(Lang::Strings::ERROR, buffer, "cloud_off", Lang::Sounds::OGG_EXCLAMATION);

            ESP_LOGW(TAG, "Check new version failed, retry in %d seconds (%d/%d)", retry_delay,
                     retry_count, MAX_RETRY);
            for (int i = 0; i < retry_delay; i++) {
                vTaskDelay(pdMS_TO_TICKS(1000));
                if (GetDeviceState() == kDeviceStateIdle) {
                    break;
                }
            }
            retry_delay *= 2;  // Double the retry delay
            continue;
        }
        retry_count = 0;
        retry_delay = 10;  // Reset retry delay

        if (ota_->HasNewVersion()) {
            if (UpgradeFirmware(ota_->GetFirmwareUrl(), ota_->GetFirmwareVersion())) {
                return;  // This line will never be reached after reboot
            }
            // If upgrade failed, continue to normal operation
        }

        // Cancel rollback only after protocol initialization reaches the main loop.
        if (!ota_->HasActivationCode() && !ota_->HasActivationChallenge()) {
            // Exit the loop if done checking new version
            break;
        }

        display->SetStatus(Lang::Strings::ACTIVATION);
        // Activation code is shown to the user and waiting for the user to input
        if (ota_->HasActivationCode()) {
            ShowActivationCode(ota_->GetActivationCode(), ota_->GetActivationMessage());
        }

        // This will block the loop until the activation is done or timeout
        for (int i = 0; i < 10; ++i) {
            ESP_LOGI(TAG, "Activating... %d/%d", i + 1, 10);
            esp_err_t err = ota_->Activate();
            if (err == ESP_OK) {
                break;
            } else if (err == ESP_ERR_TIMEOUT) {
                vTaskDelay(pdMS_TO_TICKS(3000));
            } else {
                vTaskDelay(pdMS_TO_TICKS(10000));
            }
            if (GetDeviceState() == kDeviceStateIdle) {
                break;
            }
        }
    }
}

bool Application::InitializeProtocol() {
    auto& board = Board::GetInstance();
    auto display = board.GetDisplay();
    auto codec = board.GetAudioCodec();

    display->SetStatus(Lang::Strings::LOADING_PROTOCOL);

#if CONFIG_AIVA_DEV_VOICE
    protocol_ = std::make_unique<WebsocketProtocol>();
#else
    if (ota_->HasMqttConfig()) {
        protocol_ = std::make_unique<MqttProtocol>();
    } else if (ota_->HasWebsocketConfig()) {
        protocol_ = std::make_unique<WebsocketProtocol>();
    } else {
        ESP_LOGW(TAG, "No protocol specified in the OTA config, using MQTT");
        protocol_ = std::make_unique<MqttProtocol>();
    }

#endif

    protocol_->OnConnected([this]() { DismissAlert(); });

    protocol_->OnNetworkError([this](const std::string& message) {
        last_error_message_ = message;
        xEventGroupSetBits(event_group_, MAIN_EVENT_ERROR);
    });

    protocol_->OnIncomingAudio([this](std::unique_ptr<AudioStreamPacket> packet) {
        const auto wire_index = playback_wire_frames_.fetch_add(1) + 1;
        if (GetDeviceState() == kDeviceStateSpeaking) {
            if (protocol_->HasHalfDuplexPlayback()) {
                auto id = voice_playback_.Receive();
                if (!id) {
                    const auto ignored = playback_ignored_frames_.fetch_add(1) + 1;
                    if (ignored <= 8) ESP_LOGW(TAG, "AudioIngress frame=%lu rejected=playback_guard", (unsigned long)wire_index);
                    return;
                }
                packet->playback_id = id;
                if (!audio_service_.PushPacketToDecodeQueue(std::move(packet))) {
                    ESP_LOGW(TAG, "AudioIngress frame=%lu rejected=decode_queue", (unsigned long)wire_index);
                    voice_playback_.Played(id, false);
                    Schedule([this]() { CheckVoicePlayback(); });
                }
            } else {
                audio_service_.PushPacketToDecodeQueue(std::move(packet));
            }
        } else {
            const auto ignored = playback_ignored_frames_.fetch_add(1) + 1;
            if (ignored <= 8) ESP_LOGW(TAG, "AudioIngress frame=%lu rejected=device_state state=%d", (unsigned long)wire_index, (int)GetDeviceState());
        }
    });

    protocol_->OnAudioChannelOpened([this, codec, &board]() {
        board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
        if (protocol_->server_sample_rate() != codec->output_sample_rate()) {
            ESP_LOGW(TAG,
                     "Server sample rate %d does not match device output sample rate %d, "
                     "resampling may cause distortion",
                     protocol_->server_sample_rate(), codec->output_sample_rate());
        }
    });

    auto* current_protocol = protocol_.get();
    protocol_->OnAudioChannelClosed([this, &board, current_protocol]() {
        Schedule([this, &board, current_protocol]() {
            if (protocol_.get() != current_protocol)
                return;
#if CONFIG_AIVA_LAN_BOOTSTRAP
            active_server_turn_id_.clear();
            lan_mic_admission_pending_ = false;
#endif
#if CONFIG_AIVA_LAN_BOOTSTRAP
            if (lan_network_ready_ && !protocol_->IsAudioChannelOpened()) {
                const auto delay = lan_retry_delay_seconds_;
                lan_next_action_us_ = esp_timer_get_time() +
                                      static_cast<int64_t>(delay) * 1000000LL;
                lan_retry_delay_seconds_ = delay >= 30 ? 60 : delay * 2;
                Board::GetInstance().GetDisplay()->SetStatus("Server: disconnected");
                ESP_LOGW(TAG, "LAN WebSocket lost; reconnect scheduled in %u seconds", delay);
            }
#endif
            voice_playback_.Cancel();
            board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
            auto display = Board::GetInstance().GetDisplay();
            display->SetChatMessage("system", "");
            if (protocol_ && protocol_->HasHalfDuplexPlayback())
                audio_service_.ResetDecoder();
            SetDeviceState(kDeviceStateIdle);
        });
    });

    protocol_->OnIncomingJson([this, display](const cJSON* root) {
        // Parse JSON data
        auto type = cJSON_GetObjectItem(root, "type");
        if (!cJSON_IsString(type)) {
            ESP_LOGW(TAG, "Incoming JSON message has no type");
            return;
        }
        if (strcmp(type->valuestring, "notify") == 0) {
            auto audio_url = cJSON_GetObjectItem(root, "audio_url");
            if (!cJSON_IsString(audio_url) || audio_url->valuestring[0] == '\0') {
                ESP_LOGW(TAG, "Notify message requires audio_url");
                return;
            }

            std::vector<NotifySubtitle> subtitles;
            auto subtitles_json = cJSON_GetObjectItem(root, "subtitles");
            if (subtitles_json != nullptr && !cJSON_IsArray(subtitles_json)) {
                ESP_LOGW(TAG, "Notify subtitles must be an array");
                return;
            }
            if (cJSON_IsArray(subtitles_json)) {
                cJSON* item = nullptr;
                cJSON_ArrayForEach (item, subtitles_json) {
                    auto start_ms = cJSON_GetObjectItem(item, "start_ms");
                    auto text = cJSON_GetObjectItem(item, "text");
                    if (!cJSON_IsNumber(start_ms) || start_ms->valuedouble < 0 ||
                        start_ms->valuedouble > std::numeric_limits<uint32_t>::max() ||
                        !cJSON_IsString(text)) {
                        ESP_LOGW(TAG, "Ignoring invalid notify subtitle");
                        continue;
                    }
                    subtitles.push_back({.start_ms = static_cast<uint32_t>(start_ms->valuedouble),
                                         .text = text->valuestring});
                }
            }

            const auto delivery = cJSON_GetObjectItem(root, "delivery_id");
            const auto attempt = cJSON_GetObjectItem(root, "attempt");
            const auto session = cJSON_GetObjectItem(root, "session_id");
            if ((delivery || attempt) && (!cJSON_IsString(delivery) || !cJSON_IsString(attempt)
                    || !cJSON_IsString(session) || protocol_->session_id() != session->valuestring))
                return;
            if (attempt) {
                const std::string key = attempt->valuestring;
                const std::string id = delivery->valuestring;
                if (key.size() != 48 || key.find_first_not_of("0123456789abcdef") != std::string::npos
                        || id.empty() || id.size() > 19 || id.find_first_not_of("0123456789") != std::string::npos
                        || std::string(audio_url->valuestring).compare(0, 8, "https://") != 0)
                    return;
            }
            Schedule([this, url = std::string(audio_url->valuestring), subtitles = std::move(subtitles),
                      delivery_id = std::string(delivery ? delivery->valuestring : ""),
                      attempt_id = std::string(attempt ? attempt->valuestring : ""),
                      session_id = protocol_->session_id()]() mutable {
                if (!protocol_ || protocol_->session_id() != session_id) return;
                StartNotification(std::move(url), std::move(subtitles), std::move(delivery_id), std::move(attempt_id));
            });
        } else if (strcmp(type->valuestring, "tts") == 0) {
            auto state = cJSON_GetObjectItem(root, "state");
            if (!cJSON_IsString(state)) {
                return;
            }
            if (protocol_->HasHalfDuplexPlayback()) {
                auto session = cJSON_GetObjectItem(root, "session_id");
                auto turn = cJSON_GetObjectItem(root, "turn_id");
                auto playback = cJSON_GetObjectItem(root, "playback_id");
                if (!cJSON_IsString(session) || protocol_->session_id() != session->valuestring ||
                    !cJSON_IsString(turn) || !cJSON_IsString(playback)
#if CONFIG_AIVA_LAN_BOOTSTRAP
                    || active_server_turn_id_ != turn->valuestring
#endif
                    )
                    return;
                auto chunks = cJSON_GetObjectItem(root, "audio_chunks");
                uint32_t count = cJSON_IsNumber(chunks) && chunks->valuedouble >= 1 &&
                                         chunks->valuedouble <= 100000 &&
                                         chunks->valuedouble == chunks->valueint
                                     ? static_cast<uint32_t>(chunks->valueint)
                                     : 0;
                Schedule([this, action = std::string(state->valuestring),
                          turn = std::string(turn->valuestring),
                          playback = std::string(playback->valuestring), count]() {
                    if (action == "start") {
                        if (voice_playback_.Begin(turn, playback)) {
                            playback_wire_frames_.store(0);
                            playback_ignored_frames_.store(0);
                            aborted_ = false;
                            if (!SetDeviceState(kDeviceStateSpeaking))
                                voice_playback_.Cancel();
                        }
                    } else if (action == "stop") {
                        ESP_LOGI(TAG, "AudioIngress stop expected=%lu wire=%lu ignored=%lu", (unsigned long)count,
                                 (unsigned long)playback_wire_frames_.load(), (unsigned long)playback_ignored_frames_.load());
                        if (voice_playback_.Stop(turn, playback, count))
                            CheckVoicePlayback();
                    } else if (action == "abort" && voice_playback_.Matches(turn, playback)) {
                        voice_playback_.Cancel();
                        audio_service_.ResetDecoder();
#if CONFIG_AIVA_LAN_BOOTSTRAP
                        active_server_turn_id_.clear();
                        lan_mic_admission_pending_ = false;
                        ESP_LOGI(TAG, "LAN server admitted microphone turn; enabling voice capture");
#endif
                        SetDeviceState(kDeviceStateIdle);
                    }
                });
                return;
            }
            if (strcmp(state->valuestring, "start") == 0) {
                Schedule([this]() {
                    aborted_ = false;
                    SetDeviceState(kDeviceStateSpeaking);
                });
            } else if (strcmp(state->valuestring, "stop") == 0) {
                Schedule([this]() {
                    if (GetDeviceState() == kDeviceStateSpeaking) {
                        if (listening_mode_ == kListeningModeManualStop) {
                            SetDeviceState(kDeviceStateIdle);
                        } else {
                            SetDeviceState(kDeviceStateListening);
                        }
                    }
                });
            } else if (strcmp(state->valuestring, "sentence_start") == 0) {
                auto text = cJSON_GetObjectItem(root, "text");
                if (cJSON_IsString(text)) {
                    std::vector<TextGlyph> glyphs;
                    uint8_t bpp = 0;
                    if (!TextGlyphPayload::Parse(root, glyphs, bpp)) {
                        glyphs.clear();
                    }
                    ESP_LOGI(TAG, "<< %s", text->valuestring);
                    Schedule([display, message = std::string(text->valuestring),
                              glyphs = std::move(glyphs), bpp]() {
                        display->AddTextGlyphs(glyphs, bpp);
                        display->SetChatMessage("assistant", message.c_str());
                    });
                }
            }
#if CONFIG_AIVA_LAN_BOOTSTRAP
        } else if (strcmp(type->valuestring, "status") == 0) {
            auto session = cJSON_GetObjectItem(root, "session_id");
            auto turn = cJSON_GetObjectItem(root, "turn_id");
            auto status = cJSON_GetObjectItem(root, "state");
            if (!cJSON_IsString(session) || protocol_->session_id() != session->valuestring ||
                !cJSON_IsString(turn) || !cJSON_IsString(status))
                return;
            const std::string turn_id = turn->valuestring;
            const std::string status_name = status->valuestring;
            ESP_LOGI(TAG, "Received server status=%s turn_present=%d state=%d", status_name.c_str(), !turn_id.empty(), (int)GetDeviceState());
            Schedule([this, turn_id, status_name]() {
                if (status_name == "listening") {
                    active_server_turn_id_ = turn_id;
                    if (lan_mic_admission_pending_ && GetDeviceState() == kDeviceStateListening) {
                        lan_mic_admission_pending_ = false;
                        auto display = Board::GetInstance().GetDisplay();
                        display->SetStatus(Lang::Strings::LISTENING);
                        ESP_LOGI(TAG, "Backend admission accepted; entering Listening turn=%s", turn_id.c_str());
                        if (lan_audio_buffer_overflow_) {
                            lan_audio_buffer_overflow_ = false;
                            lan_audio_capture_pending_ = false;
                            lan_pending_audio_.clear();
                            lan_pending_wake_audio_.clear();
                            protocol_->SendAbortSpeaking(kAbortReasonNone, turn_id);
                            active_server_turn_id_.clear();
                            display->SetStatus("Audio buffer full; try again");
                            SetDeviceState(kDeviceStateIdle);
                            return;
                        }
                        while (!lan_pending_wake_audio_.empty()) {
                            auto packet = std::move(lan_pending_wake_audio_.front());
                            lan_pending_wake_audio_.pop_front();
                            if (!protocol_->SendAudio(std::move(packet))) {
                                lan_pending_audio_.clear();
                                lan_audio_capture_pending_ = false;
                                protocol_->SendAbortSpeaking(kAbortReasonNone, turn_id);
                                active_server_turn_id_.clear();
                                SetDeviceState(kDeviceStateIdle);
                                return;
                            }
                            ++lan_audio_packets_sent_;
                        }
                        while (!lan_pending_audio_.empty()) {
                            auto packet = std::move(lan_pending_audio_.front());
                            lan_pending_audio_.pop_front();
                            if (!protocol_->SendAudio(std::move(packet))) {
                                lan_audio_capture_pending_ = false;
                                protocol_->SendAbortSpeaking(kAbortReasonNone, turn_id);
                                active_server_turn_id_.clear();
                                SetDeviceState(kDeviceStateIdle);
                                return;
                            }
                            ++lan_audio_packets_sent_;
                        }
                        lan_audio_capture_pending_ = false;
                        lan_turn_speech_seen_ = lan_vad_speech_seen_.load();
                        audio_service_.EnableVoiceProcessing(true);
                        ConfigureWakeWordForListening();
                        const auto silence_since = lan_vad_silence_since_us_.load();
                        if (!audio_service_.IsVoiceDetected() && lan_turn_speech_seen_ && silence_since > 0) {
                            const auto remaining = kLanEndOfSpeechUs - (esp_timer_get_time() - silence_since);
                            if (remaining <= 0) {
                                xEventGroupSetBits(event_group_, MAIN_EVENT_VAD_SILENCE_TIMEOUT);
                                ESP_LOGI(TAG, "LAN_VAD timer_expire reason=admission remaining_us=%lld", static_cast<long long>(remaining));
                            } else if (lan_vad_silence_timer_ != nullptr) {
                                const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
                                const auto timer_start = esp_timer_start_once(lan_vad_silence_timer_, remaining);
                                ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=admission_reset result=%d", static_cast<int>(timer_stop));
                                ESP_LOGI(TAG, "LAN_VAD timer_start reason=admission delay_us=%lld result=%d", static_cast<long long>(remaining), static_cast<int>(timer_start));
                            }
                        }
                    }
                    return;
                }
                if (active_server_turn_id_ != turn_id)
                    return;
                if (status_name == "processing") {
                    if (lan_vad_silence_timer_ != nullptr) {
                        const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
                        ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=processing result=%d", static_cast<int>(timer_stop));
                    }
                    lan_audio_capture_pending_ = false;
                    if (GetDeviceState() == kDeviceStateListening) {
                        SetDeviceState(kDeviceStateIdle);
                    }
                    // Queued so the standby text of the idle state does not replace it.
                    Schedule([]() {
                        Board::GetInstance().GetDisplay()->SetStatus("Đang xử lý...");
                    });
                } else if (status_name == "failed") {
                    active_server_turn_id_.clear();
                    lan_mic_admission_pending_ = false;
                    lan_audio_capture_pending_ = false;
                    lan_pending_audio_.clear();
                    lan_pending_wake_audio_.clear();
                    Board::GetInstance().GetDisplay()->SetStatus("Request failed");
                } else if (status_name == "cancelled") {
                    active_server_turn_id_.clear();
                    lan_mic_admission_pending_ = false;
                    lan_audio_capture_pending_ = false;
                    lan_pending_audio_.clear();
                    lan_pending_wake_audio_.clear();
                    voice_playback_.Cancel();
                    audio_service_.ResetDecoder();
                    SetDeviceState(kDeviceStateIdle);
                }
            });
#endif
        } else if (strcmp(type->valuestring, "heartbeat") == 0) {
            // Heartbeat acknowledgements only confirm session liveness.
        } else if (strcmp(type->valuestring, "stt") == 0) {
            auto text = cJSON_GetObjectItem(root, "text");
            if (cJSON_IsString(text)) {
                std::vector<TextGlyph> glyphs;
                uint8_t bpp = 0;
                if (!TextGlyphPayload::Parse(root, glyphs, bpp)) {
                    glyphs.clear();
                }
                ESP_LOGI(TAG, ">> %s", text->valuestring);
                Schedule([display, message = std::string(text->valuestring),
                          glyphs = std::move(glyphs), bpp]() {
                    display->AddTextGlyphs(glyphs, bpp);
                    display->SetChatMessage("user", message.c_str());
                });
            }
        } else if (strcmp(type->valuestring, "llm") == 0) {
            auto emotion = cJSON_GetObjectItem(root, "emotion");
            if (cJSON_IsString(emotion)) {
                Schedule([display, emotion_str = std::string(emotion->valuestring)]() {
                    display->SetEmotion(emotion_str.c_str());
                });
            }
        } else if (strcmp(type->valuestring, "mcp") == 0) {
            auto payload = cJSON_GetObjectItem(root, "payload");
            if (cJSON_IsObject(payload)) {
                McpServer::GetInstance().ParseMessage(payload);
            }
        } else if (strcmp(type->valuestring, "system") == 0) {
            auto command = cJSON_GetObjectItem(root, "command");
            if (cJSON_IsString(command)) {
                ESP_LOGI(TAG, "System command: %s", command->valuestring);
                if (strcmp(command->valuestring, "reboot") == 0) {
                    // Do a reboot if user requests a OTA update
                    Schedule([this]() { Reboot(); });
                } else {
                    ESP_LOGW(TAG, "Unknown system command: %s", command->valuestring);
                }
            }
        } else if (strcmp(type->valuestring, "alert") == 0) {
            auto status = cJSON_GetObjectItem(root, "status");
            auto message = cJSON_GetObjectItem(root, "message");
            auto emotion = cJSON_GetObjectItem(root, "emotion");
            if (cJSON_IsString(status) && cJSON_IsString(message) && cJSON_IsString(emotion)) {
                Alert(status->valuestring, message->valuestring, emotion->valuestring,
                      Lang::Sounds::OGG_VIBRATION);
            } else {
                ESP_LOGW(TAG, "Alert command requires status, message and emotion");
            }
#if CONFIG_RECEIVE_CUSTOM_MESSAGE
        } else if (strcmp(type->valuestring, "custom") == 0) {
            auto payload = cJSON_GetObjectItem(root, "payload");
            ESP_LOGI(TAG, "Received custom message: %s", cJSON_PrintUnformatted(root));
            if (cJSON_IsObject(payload)) {
                Schedule(
                    [this, display, payload_str = std::string(cJSON_PrintUnformatted(payload))]() {
                        display->SetChatMessage("system", payload_str.c_str());
                    });
            } else {
                ESP_LOGW(TAG, "Invalid custom message format: missing payload");
            }
#endif
        } else {
            ESP_LOGW(TAG, "Unknown message type: %s", type->valuestring);
        }
    });

    return protocol_->Start();
}

void Application::ShowActivationCode(const std::string& code, const std::string& message) {
    struct digit_sound {
        char digit;
        const std::string_view& sound;
    };
    static const std::array<digit_sound, 10> digit_sounds{
        {digit_sound{'0', Lang::Sounds::OGG_0}, digit_sound{'1', Lang::Sounds::OGG_1},
         digit_sound{'2', Lang::Sounds::OGG_2}, digit_sound{'3', Lang::Sounds::OGG_3},
         digit_sound{'4', Lang::Sounds::OGG_4}, digit_sound{'5', Lang::Sounds::OGG_5},
         digit_sound{'6', Lang::Sounds::OGG_6}, digit_sound{'7', Lang::Sounds::OGG_7},
         digit_sound{'8', Lang::Sounds::OGG_8}, digit_sound{'9', Lang::Sounds::OGG_9}}};

    // This sentence uses 9KB of SRAM, so we need to wait for it to finish
    Alert(Lang::Strings::ACTIVATION, message.c_str(), "link", Lang::Sounds::OGG_ACTIVATION);

    for (const auto& digit : code) {
        auto it = std::find_if(digit_sounds.begin(), digit_sounds.end(),
                               [digit](const digit_sound& ds) { return ds.digit == digit; });
        if (it != digit_sounds.end()) {
            audio_service_.PlaySound(it->sound);
        }
    }
}

void Application::Alert(const char* status, const char* message, const char* emotion,
                        const std::string_view& sound) {
    ESP_LOGW(TAG, "Alert [%s] %s: %s", emotion, status, message);
    auto display = Board::GetInstance().GetDisplay();
    display->SetStatus(status);
    display->SetEmotion(emotion);
    display->SetChatMessage("system", message);
    if (!sound.empty()) {
        audio_service_.PlaySound(sound);
    }
}

void Application::DismissAlert() {
    if (GetDeviceState() == kDeviceStateIdle) {
        auto display = Board::GetInstance().GetDisplay();
        display->SetStatus(Lang::Strings::STANDBY);
        display->SetEmotion("neutral");
        display->SetChatMessage("system", "");
    }
}

void Application::ToggleChatState() { xEventGroupSetBits(event_group_, MAIN_EVENT_TOGGLE_CHAT); }

void Application::StartListening() { xEventGroupSetBits(event_group_, MAIN_EVENT_START_LISTENING); }

void Application::StopListening() { xEventGroupSetBits(event_group_, MAIN_EVENT_STOP_LISTENING); }

void Application::HandleToggleChatEvent() {
    auto state = GetDeviceState();
    if (state == kDeviceStateNotifying) {
        StopNotification();
        state = kDeviceStateIdle;
    }

    if (state == kDeviceStateActivating) {
        SetDeviceState(kDeviceStateIdle);
        return;
    } else if (state == kDeviceStateWifiConfiguring) {
        audio_service_.EnableAudioTesting(true);
        SetDeviceState(kDeviceStateAudioTesting);
        return;
    } else if (state == kDeviceStateAudioTesting) {
        audio_service_.EnableAudioTesting(false);
        SetDeviceState(kDeviceStateWifiConfiguring);
        return;
    }

    if (!protocol_) {
        ESP_LOGE(TAG, "Protocol not initialized");
        return;
    }

    if (state == kDeviceStateIdle) {
        ListeningMode mode = GetDefaultListeningMode();
        if (!protocol_->IsAudioChannelOpened()) {
            SetDeviceState(kDeviceStateConnecting);
            // Schedule to let the state change be processed first (UI update)
            Schedule([this, mode]() { ContinueOpenAudioChannel(mode); });
            return;
        }
        SetListeningMode(mode);
    } else if (state == kDeviceStateSpeaking) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (protocol_->HasHalfDuplexPlayback()) {
            AbortActiveLanTurn();
            SetListeningMode(GetDefaultListeningMode());
            return;
        }
#endif
        AbortSpeaking(kAbortReasonNone);
    } else if (state == kDeviceStateListening) {
        if (protocol_->HasHalfDuplexPlayback()) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
            // A second press ends the admitted turn and sends it; the session stays open.
            if (!lan_mic_admission_pending_ && !active_server_turn_id_.empty())
                HandleStopListeningEvent();
#endif
            return;
        }
        protocol_->CloseAudioChannel();
    }
}

void Application::ContinueOpenAudioChannel(ListeningMode mode) {
    // Check state again in case it was changed during scheduling
    if (GetDeviceState() != kDeviceStateConnecting) {
        return;
    }

    // Switch to performance mode before connecting to reduce latency
    auto& board = Board::GetInstance();
    board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);

    if (!protocol_->IsAudioChannelOpened()) {
        if (!protocol_->OpenAudioChannel()) {
            // Return to idle so the device is not stuck in the connecting
            // state (not every failure path reports a network error)
            SetDeviceState(kDeviceStateIdle);
            return;
        }
    }

    SetListeningMode(mode);
}

void Application::HandleStartListeningEvent() {
    auto state = GetDeviceState();
    if (protocol_ && protocol_->HasHalfDuplexPlayback() && state == kDeviceStateSpeaking)
        return;

    if (state == kDeviceStateNotifying) {
        StopNotification();
        state = kDeviceStateIdle;
    }

    if (state == kDeviceStateActivating) {
        SetDeviceState(kDeviceStateIdle);
        return;
    } else if (state == kDeviceStateWifiConfiguring) {
        audio_service_.EnableAudioTesting(true);
        SetDeviceState(kDeviceStateAudioTesting);
        return;
    }

    if (!protocol_) {
        ESP_LOGE(TAG, "Protocol not initialized");
        return;
    }

    if (state == kDeviceStateIdle) {
        if (!protocol_->IsAudioChannelOpened()) {
            SetDeviceState(kDeviceStateConnecting);
            // Schedule to let the state change be processed first (UI update)
            Schedule([this]() { ContinueOpenAudioChannel(kListeningModeManualStop); });
            return;
        }
        SetListeningMode(kListeningModeManualStop);
    } else if (state == kDeviceStateSpeaking) {
        AbortSpeaking(kAbortReasonNone);
        SetListeningMode(kListeningModeManualStop);
    }
}

void Application::HandleStopListeningEvent() {
    auto state = GetDeviceState();
    if (protocol_ && protocol_->HasHalfDuplexPlayback() && state == kDeviceStateSpeaking)
        return;

    if (state == kDeviceStateNotifying) {
        StopNotification();
    } else if (state == kDeviceStateAudioTesting) {
        audio_service_.EnableAudioTesting(false);
        SetDeviceState(kDeviceStateWifiConfiguring);
        return;
    } else if (state == kDeviceStateListening) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        ESP_LOGI(TAG, "LAN microphone turn ended; Opus packets sent=%lu speech_seen=%d",
                 static_cast<unsigned long>(lan_audio_packets_sent_),
                 lan_vad_speech_seen_.load() ? 1 : 0);
        if (lan_vad_silence_timer_ != nullptr) {
            const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
            ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=listen_stop result=%d", static_cast<int>(timer_stop));
        }
        lan_vad_speech_seen_.store(false);
        lan_vad_silence_since_us_.store(0);
        lan_turn_speech_seen_ = false;
        lan_audio_capture_pending_ = false;
        lan_pending_audio_.clear();
        lan_pending_wake_audio_.clear();
        lan_mic_admission_pending_ = false;
#endif
        if (protocol_) {
            protocol_->SendStopListening();
        }
        SetDeviceState(kDeviceStateIdle);
    }
}

void Application::HandleLanVadSilenceTimeout() {
#if CONFIG_AIVA_LAN_BOOTSTRAP
    const auto silence_since = lan_vad_silence_since_us_.load();
    if (GetDeviceState() != kDeviceStateListening || active_server_turn_id_.empty() ||
        lan_mic_admission_pending_ || !lan_vad_speech_seen_.load() ||
        audio_service_.IsVoiceDetected() || silence_since == 0 ||
        esp_timer_get_time() - silence_since < kLanEndOfSpeechUs) {
        ESP_LOGI(TAG, "LAN_VAD timeout_blocked state=%d admitted=%d pending=%d seen=%d voice=%d silence_since_us=%lld now_us=%lld", static_cast<int>(GetDeviceState()), !active_server_turn_id_.empty(), lan_mic_admission_pending_, lan_vad_speech_seen_.load(), audio_service_.IsVoiceDetected(), static_cast<long long>(silence_since), static_cast<long long>(esp_timer_get_time()));
        return;
    }
    lan_vad_speech_seen_.store(false);
    lan_vad_silence_since_us_.store(0);
    lan_turn_speech_seen_ = false;
    ESP_LOGI(TAG, "LAN_VAD timeout_accepted elapsed_us=%lld", static_cast<long long>(esp_timer_get_time() - silence_since));
    HandleStopListeningEvent();  // Device-side boundary; the server also detects the end of speech.
#endif
}

void Application::HandleWakeWordDetectedEvent() {
    if (!protocol_) {
        return;
    }

    auto state = GetDeviceState();
    if (protocol_->HasHalfDuplexPlayback() && state == kDeviceStateListening) {
        ConfigureWakeWordForListening();
        return;  // Keep the existing capture; never admit a duplicate turn.
    }
    if (protocol_ && protocol_->HasHalfDuplexPlayback() && state == kDeviceStateSpeaking)
        return;
    auto wake_word = audio_service_.GetLastWakeWord();
    ESP_LOGI(TAG, "Wake word detected: %s (state: %d)", wake_word.c_str(), (int)state);

    if (state == kDeviceStateIdle) {
        BeginWakeWordInvoke(wake_word);
    } else if (state == kDeviceStateNotifying) {
        StopNotification();
        BeginWakeWordInvoke(wake_word);
    } else if (state == kDeviceStateSpeaking || state == kDeviceStateListening) {
        AbortSpeaking(kAbortReasonWakeWordDetected);
        // Clear send queue to avoid sending residues to server
        while (audio_service_.PopPacketFromSendQueue())
            ;

        if (state == kDeviceStateListening) {
            protocol_->SendStartListening(GetDefaultListeningMode());
            audio_service_.ResetDecoder();
            audio_service_.PlaySound(Lang::Sounds::OGG_POPUP);
            // Re-enable wake word detection as it was stopped by the detection itself
            audio_service_.EnableWakeWordDetection(true);
        } else {
            // Play popup sound and start listening again
            play_popup_on_listening_ = true;
            SetListeningMode(GetDefaultListeningMode());
        }
    } else if (state == kDeviceStateActivating) {
        // Restart the activation check if the wake word is detected during activation
        SetDeviceState(kDeviceStateIdle);
    }
}

void Application::BeginWakeWordInvoke(const std::string& wake_word) {
    ESP_LOGI(TAG, "BeginWakeWordInvoke word=%s state=%d channel_open=%d", wake_word.c_str(), (int)GetDeviceState(), protocol_ && protocol_->IsAudioChannelOpened());
    // Must run in the main task with the device in idle state
    audio_service_.EncodeWakeWord();

    // Always pass through the connecting state, even if the audio channel is
    // already opened. ContinueWakeWordInvoke() rejects any other state, so
    // skipping this transition would silently drop the wake word invocation.
    if (!SetDeviceState(kDeviceStateConnecting)) {
        ESP_LOGW(TAG, "Wake invoke rejected: cannot enter connecting state=%d", (int)GetDeviceState());
        // Wake word detection was stopped by the detection itself; restore it
        // so the device does not become unresponsive to wake words.
        audio_service_.EnableWakeWordDetection(true);
        return;
    }

#if CONFIG_AIVA_LAN_BOOTSTRAP
    lan_audio_capture_pending_ = true;
    lan_audio_buffer_overflow_ = false;
    lan_pending_audio_.clear();
    lan_pending_wake_audio_.clear();
    lan_vad_speech_seen_.store(false);
    lan_vad_silence_since_us_.store(0);
    if (lan_vad_silence_timer_ != nullptr) {
        const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
        ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=wake_reset result=%d", static_cast<int>(timer_stop));
    }
    // Keep the existing AFE/VAD active while the server admits the turn.
    // Encoded frames are held in the bounded RAM queue until its scoped ACK.
    audio_service_.EnableVoiceProcessing(true);
#endif

    if (!protocol_->IsAudioChannelOpened()) {
        // Schedule to let the state change be processed first (UI update),
        // then continue with OpenAudioChannel which may block for ~1 second
        Schedule([this, wake_word]() { ContinueWakeWordInvoke(wake_word); });
        return;
    }
    // Channel already opened, continue directly
    ContinueWakeWordInvoke(wake_word);
}

void Application::ContinueWakeWordInvoke(const std::string& wake_word) {
    ESP_LOGI(TAG, "ContinueWakeWordInvoke state=%d channel_open=%d", (int)GetDeviceState(), protocol_ && protocol_->IsAudioChannelOpened());
    // Check state again in case it was changed during scheduling
    if (GetDeviceState() != kDeviceStateConnecting) {
        return;
    }

    // Switch to performance mode before connecting to reduce latency
    auto& board = Board::GetInstance();
    board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);

    if (!protocol_->IsAudioChannelOpened()) {
        if (!protocol_->OpenAudioChannel()) {
            ESP_LOGW(TAG, "OpenAudioChannel failed during wake invoke");
            // Return to idle so the device is not stuck in the connecting
            // state (not every failure path reports a network error), and
            // wake word detection is re-enabled by the idle state handler.
            SetDeviceState(kDeviceStateIdle);
            return;
        }
    }

    if (protocol_->HasHalfDuplexPlayback()) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        while (auto packet = audio_service_.PopWakeWordPacket()) {
            if (lan_pending_wake_audio_.size() >= MAX_SEND_PACKETS_IN_QUEUE) {
                lan_audio_buffer_overflow_ = true;
                lan_pending_wake_audio_.clear();
                break;
            }
            lan_pending_wake_audio_.push_back(std::move(packet));
        }
#else
        while (audio_service_.PopWakeWordPacket()) {
        }
#endif
#if CONFIG_AIVA_LAN_BOOTSTRAP
        SetListeningMode(kListeningModeManualStop);
        ESP_LOGI(TAG, "Wake invoke sent listen.start; awaiting backend admission");
#else
        SetListeningMode(kListeningModeAutoStop);
#endif
        return;
    }
    ESP_LOGI(TAG, "Wake word detected: %s", wake_word.c_str());
#if CONFIG_SEND_WAKE_WORD_DATA
    // Encode and send the wake word data to the server
    while (auto packet = audio_service_.PopWakeWordPacket()) {
        protocol_->SendAudio(std::move(packet));
    }
    // Set the chat state to wake word detected
    protocol_->SendWakeWordDetected(wake_word);
    SetListeningMode(GetDefaultListeningMode());
#else
    // Set flag to play popup sound after state changes to listening
    // (PlaySound here would be cleared by ResetDecoder in EnableVoiceProcessing)
    play_popup_on_listening_ = true;
    SetListeningMode(GetDefaultListeningMode());
#endif
}

void Application::HandleStateChangedEvent() {
    DeviceState new_state = state_machine_.GetState();
    clock_ticks_ = 0;
    // Any state change invalidates a pending deferred listening start;
    // the Listening case below re-arms it when needed.
    pending_listening_start_ = false;

    auto& board = Board::GetInstance();
    auto display = board.GetDisplay();
    auto led = board.GetLed();
    led->OnStateChanged();

    switch (new_state) {
        case kDeviceStateUnknown:
        case kDeviceStateIdle:
#if CONFIG_AIVA_LAN_BOOTSTRAP
            if (lan_vad_silence_timer_ != nullptr) {
                const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
                ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=idle result=%d", static_cast<int>(timer_stop));
            }
            lan_vad_speech_seen_.store(false);
            lan_vad_silence_since_us_.store(0);
            lan_turn_speech_seen_ = false;
            lan_audio_capture_pending_ = false;
            lan_audio_buffer_overflow_ = false;
            lan_mic_admission_pending_ = false;
            lan_pending_audio_.clear();
            lan_pending_wake_audio_.clear();
#endif
            display->SetStatus(Lang::Strings::STANDBY);
            display->ClearChatMessages();    // Clear messages first
            display->SetEmotion("neutral");  // Then set emotion (wechat mode checks child count)
            audio_service_.EnableVoiceProcessing(false);
            audio_service_.EnableWakeWordDetection(true);
            break;
        case kDeviceStateConnecting:
            display->SetStatus(Lang::Strings::CONNECTING);
            display->SetEmotion("neutral");
            display->SetChatMessage("system", "");
            break;
        case kDeviceStateListening:
#if CONFIG_AIVA_LAN_BOOTSTRAP
            display->SetStatus("Đang nghe...");
#else
            display->SetStatus(Lang::Strings::LISTENING);
#endif
            display->SetEmotion("neutral");

            // LAN half-duplex turns must begin with an explicit start event and
            // wait for the server's admission acknowledgement before mic capture.
#if CONFIG_AIVA_LAN_BOOTSTRAP
            if (protocol_ && protocol_->HasHalfDuplexPlayback()) {
                StartListeningAudio();
            } else
#endif
            // Make sure the audio processor is running
            if (play_popup_on_listening_ || !audio_service_.IsAudioProcessorRunning()) {
                // For auto mode, wait for the playback queue to drain before enabling
                // voice processing. This prevents audio truncation when STOP arrives
                // late due to network jitter. Instead of blocking the main loop here,
                // defer the start until MAIN_EVENT_PLAYBACK_DRAINED arrives.
                if (listening_mode_ == kListeningModeAutoStop && !audio_service_.IsPlaybackIdle()) {
                    pending_listening_start_ = true;
                } else {
                    StartListeningAudio();
                }
            } else {
                ConfigureWakeWordForListening();
            }
            break;
        case kDeviceStateSpeaking:
            if (protocol_ && protocol_->HasHalfDuplexPlayback()) {
                display->SetStatus("Đang trả lời...");
            } else {
                display->SetStatus(Lang::Strings::SPEAKING);
            }

            if (listening_mode_ != kListeningModeRealtime) {
                audio_service_.EnableVoiceProcessing(false);
                // Only AFE wake word can be detected in speaking mode
                audio_service_.EnableWakeWordDetection(
                    (!protocol_ || !protocol_->HasHalfDuplexPlayback()) &&
                    audio_service_.IsAfeWakeWord());
            }
            audio_service_.ResetDecoder();
            CheckVoicePlayback();
            break;
        case kDeviceStateNotifying:
            display->SetStatus(Lang::Strings::SPEAKING);
            audio_service_.EnableVoiceProcessing(false);
            audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());
            break;
        case kDeviceStateWifiConfiguring:
            audio_service_.EnableVoiceProcessing(false);
            audio_service_.EnableWakeWordDetection(false);
            break;
        default:
            // Do nothing
            break;
    }
}

void Application::StartListeningAudio() {
    // Runs in the main loop, either directly from HandleStateChangedEvent or
    // deferred via MAIN_EVENT_PLAYBACK_DRAINED once the playback queue drains.
    if (GetDeviceState() != kDeviceStateListening) {
        return;
    }
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (lan_mic_admission_pending_ || !active_server_turn_id_.empty())
        return;
    lan_audio_packets_sent_ = 0;
    if (!lan_audio_capture_pending_) {
        lan_vad_speech_seen_.store(false);
        lan_vad_silence_since_us_.store(0);
        lan_turn_speech_seen_ = false;
        if (lan_vad_silence_timer_ != nullptr) {
            const auto timer_stop = esp_timer_stop(lan_vad_silence_timer_);
            ESP_LOGI(TAG, "LAN_VAD timer_cancel reason=listen_start_reset result=%d", static_cast<int>(timer_stop));
        }
        // Reuse wake-word pre-admission capture for BOOT as well. Keep frames
        // in the existing bounded queue; transmit only after scoped admission.
        lan_audio_capture_pending_ = true;
        lan_audio_buffer_overflow_ = false;
        lan_pending_audio_.clear();
        lan_pending_wake_audio_.clear();
        audio_service_.EnableVoiceProcessing(true);
        ConfigureWakeWordForListening();
    }
#endif

    // Send the start listening command
    protocol_->SendStartListening(listening_mode_);
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (protocol_->HasHalfDuplexPlayback()) {
        // Wait for the server's turn-scoped acknowledgement after BE admission;
        // do not put microphone audio on the socket while quota admission runs.
        lan_mic_admission_pending_ = true;
        Board::GetInstance().GetDisplay()->SetStatus("Đang nghe...");
        return;
    }
#endif
    audio_service_.EnableVoiceProcessing(true);

    ConfigureWakeWordForListening();

    // Play popup sound after ResetDecoder (in EnableVoiceProcessing) has been called
    if (play_popup_on_listening_) {
        play_popup_on_listening_ = false;
        audio_service_.PlaySound(Lang::Sounds::OGG_POPUP);
    }
}

void Application::ConfigureWakeWordForListening() {
#ifdef CONFIG_WAKE_WORD_DETECTION_IN_LISTENING
    // Enable wake word detection in listening mode (configured via Kconfig)
    audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());
#else
    // Disable wake word detection in listening mode
    audio_service_.EnableWakeWordDetection(false);
#endif
}

void Application::SendNotificationResult(const std::string& delivery, const std::string& attempt, const char* state) {
    if (!protocol_ || delivery.empty() || attempt.empty()) return;
    auto* json = cJSON_CreateObject();
    if (!json) return;
    cJSON_AddStringToObject(json, "type", "notify_ack");
    cJSON_AddStringToObject(json, "session_id", protocol_->session_id().c_str());
    cJSON_AddStringToObject(json, "delivery_id", delivery.c_str());
    cJSON_AddStringToObject(json, "attempt", attempt.c_str());
    cJSON_AddStringToObject(json, "state", state);
    auto* text = cJSON_PrintUnformatted(json);
    if (text) {
        protocol_->SendNotifyAck(text);
        cJSON_free(text);
    }
    cJSON_Delete(json);
}

void Application::StartNotification(std::string audio_url, std::vector<NotifySubtitle> subtitles,
                                    std::string delivery, std::string attempt) {
    if (GetDeviceState() != kDeviceStateIdle || notify_player_.IsBusy()) {
        SendNotificationResult(delivery, attempt, "failed");
        ESP_LOGW(TAG, "Ignoring notify message while device is busy");
        return;
    }

    auto& board = Board::GetInstance();
    board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
    audio_service_.EnableVoiceProcessing(false);
    audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());
    audio_service_.ReleaseWakeWordResources();
    while (audio_service_.PopPacketFromSendQueue()) {
        // Discard microphone audio left over from a previous conversation.
    }

    if (!SetDeviceState(kDeviceStateNotifying)) {
        SendNotificationResult(delivery, attempt, "failed");
        board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
        return;
    }

    audio_service_.ResetDecoder();
    notification_delivery_ = std::move(delivery);
    notification_attempt_ = std::move(attempt);
    notification_playback_id_ = ((notification_playback_id_ + 1) & 0x3fffffff) |
        (notification_attempt_.empty() ? 0 : 0xc0000000u);
    if (!notification_playback_id_) notification_playback_id_ = 1;
    const uint32_t playback_id = notification_playback_id_;
    audio_service_.PlaySound(Lang::Sounds::OGG_POPUP);

    bool started = notify_player_.Start(
        std::move(audio_url), std::move(subtitles), playback_id,
        [this](uint32_t id, const std::string& text) {
            Schedule([this, id, text]() {
                if (GetDeviceState() == kDeviceStateNotifying && notification_playback_id_ == id) {
                    Board::GetInstance().GetDisplay()->SetChatMessage("assistant", text.c_str());
                }
            });
        },
        [this](uint32_t id, bool success) {
            Schedule([this, id, success]() { HandleNotificationFinished(id, success); });
        }, notification_attempt_);

    if (!started) {
        SendNotificationResult(std::exchange(notification_delivery_, {}), std::exchange(notification_attempt_, {}), "failed");
        ESP_LOGE(TAG, "Failed to start notification playback");
        StopNotification();
    }
}

void Application::StopNotification() {
    SendNotificationResult(std::exchange(notification_delivery_, {}), std::exchange(notification_attempt_, {}), "interrupted");
    notify_player_.Stop();
    audio_service_.ResetDecoder();
    auto& board = Board::GetInstance();
    board.GetDisplay()->SetChatMessage("assistant", "");
    board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
    if (GetDeviceState() == kDeviceStateNotifying) {
        SetDeviceState(kDeviceStateIdle);
    }
}

void Application::HandleNotificationFinished(uint32_t playback_id, bool success) {
    if (GetDeviceState() != kDeviceStateNotifying || notification_playback_id_ != playback_id) {
        return;
    }
    ESP_LOGI(TAG, "Notification playback %lu %s", static_cast<unsigned long>(playback_id),
             success ? "completed" : "failed");
    SendNotificationResult(std::exchange(notification_delivery_, {}), std::exchange(notification_attempt_, {}),
                           success ? "completed" : "failed");
    StopNotification();
}

void Application::Schedule(std::function<void()>&& callback) {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        main_tasks_.push_back(std::move(callback));
    }
    xEventGroupSetBits(event_group_, MAIN_EVENT_SCHEDULE);
}

void Application::AbortSpeaking(AbortReason reason) {
    ESP_LOGI(TAG, "Abort speaking");
    aborted_ = true;
    if (protocol_) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (protocol_->HasHalfDuplexPlayback() && !active_server_turn_id_.empty()) {
            protocol_->SendAbortSpeaking(reason, active_server_turn_id_);
            return;
        }
#endif
        protocol_->SendAbortSpeaking(reason);
    }
}

void Application::AbortActiveLanTurn() {
#if CONFIG_AIVA_LAN_BOOTSTRAP
    if (!protocol_ || !protocol_->HasHalfDuplexPlayback() || active_server_turn_id_.empty())
        return;
    aborted_ = true;
    protocol_->SendAbortSpeaking(kAbortReasonNone, active_server_turn_id_);
    voice_playback_.Cancel();
    audio_service_.ResetDecoder();
    active_server_turn_id_.clear();
    lan_mic_admission_pending_ = false;
    SetDeviceState(kDeviceStateIdle);
#endif
}

void Application::SetListeningMode(ListeningMode mode) {
    // An already-open LAN socket skips ContinueOpenAudioChannel. BOOT must
    // restore the same active-audio WiFi policy as wake-word activation;
    // bootstrap may have put that persistent connection in LOW_POWER.
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
    listening_mode_ = mode;
    SetDeviceState(kDeviceStateListening);
}

void Application::CheckVoicePlayback() {
    if (!notification_attempt_.empty() && GetDeviceState() == kDeviceStateNotifying
            && audio_service_.IsPlaybackIdle() && Board::GetInstance().GetAudioCodec()->IsOutputDrained()) {
        notify_player_.OnPlaybackDrained();
    }
    if (!protocol_ || !protocol_->HasHalfDuplexPlayback())
        return;
    auto event = voice_playback_.Poll(audio_service_.IsPlaybackIdle(),
                                      Board::GetInstance().GetAudioCodec()->IsOutputDrained(),
                                      protocol_->HasPlaybackProgress());
    if (event.state == VoicePlaybackGuard::State::None)
        return;
    const char* state = event.state == VoicePlaybackGuard::State::Ready      ? "ready"
                        : event.state == VoicePlaybackGuard::State::Complete ? "complete"
                        : event.state == VoicePlaybackGuard::State::Progress ? "progress"
                                                                             : "failed";
    ESP_LOGI(TAG, "Playback state=%s received=%lu played=%lu queue_idle=%d output_drained=%d",
             state, (unsigned long)event.chunks, (unsigned long)event.played,
             audio_service_.IsPlaybackIdle(), Board::GetInstance().GetAudioCodec()->IsOutputDrained());
    if (event.state == VoicePlaybackGuard::State::Complete || event.state == VoicePlaybackGuard::State::Failed)
        audio_service_.LogAudioDiagnostics();
    bool sent = protocol_->SendPlaybackEvent(state, event.turn, event.playback, event.chunks,
        event.state == VoicePlaybackGuard::State::Progress ? event.played : UINT32_MAX);
    if (event.state == VoicePlaybackGuard::State::Complete && sent) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (active_server_turn_id_ == event.turn)
            active_server_turn_id_.clear();
#endif
        if (listening_mode_ == kListeningModeManualStop)
            SetDeviceState(kDeviceStateIdle);
#if CONFIG_AIVA_LAN_BOOTSTRAP
        else if (protocol_ && protocol_->HasHalfDuplexPlayback())
            // Cloud replies must finish before the user explicitly starts the
            // next turn. Idle keeps only the firmware wake detector active.
            SetDeviceState(kDeviceStateIdle);
#endif
        else
            SetListeningMode(kListeningModeAutoStop);
    } else if (!sent || event.state == VoicePlaybackGuard::State::Failed) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        if (active_server_turn_id_ == event.turn)
            active_server_turn_id_.clear();
#endif
        voice_playback_.Cancel();
        audio_service_.ResetDecoder();
        SetDeviceState(kDeviceStateIdle);
    }
}

ListeningMode Application::GetDefaultListeningMode() const {
    if (protocol_ && protocol_->HasHalfDuplexPlayback()) {
#if CONFIG_AIVA_LAN_BOOTSTRAP
        // The LAN server requires an explicit stop boundary; AFE VAD below
        // owns the 2 s silence timer and emits exactly one listen.stop.
        return kListeningModeManualStop;
#else
        return kListeningModeAutoStop;
#endif
    }
    return aec_mode_ == kAecOff ? kListeningModeAutoStop : kListeningModeRealtime;
}

void Application::Reboot() {
    ESP_LOGI(TAG, "Rebooting...");
    if (GetDeviceState() == kDeviceStateNotifying) {
        StopNotification();
    }
    // Disconnect the audio channel
    if (protocol_ && protocol_->IsAudioChannelOpened()) {
        protocol_->CloseAudioChannel();
    }
    protocol_.reset();
    audio_service_.Stop();

    vTaskDelay(pdMS_TO_TICKS(1000));
    esp_restart();
}

bool Application::UpgradeFirmware(const std::string& url, const std::string& version) {
    auto& board = Board::GetInstance();
    auto display = board.GetDisplay();

    std::string upgrade_url = url;
    std::string version_info = version.empty() ? "(Manual upgrade)" : version;

    if (GetDeviceState() == kDeviceStateNotifying) {
        StopNotification();
    }

    // Close audio channel if it's open
    if (protocol_ && protocol_->IsAudioChannelOpened()) {
        ESP_LOGI(TAG, "Closing audio channel before firmware upgrade");
        protocol_->CloseAudioChannel();
    }
    ESP_LOGI(TAG, "Starting firmware upgrade");

    Alert(Lang::Strings::OTA_UPGRADE, Lang::Strings::UPGRADING, "download",
          Lang::Sounds::OGG_UPGRADE);
    vTaskDelay(pdMS_TO_TICKS(3000));

    SetDeviceState(kDeviceStateUpgrading);

    std::string message = std::string(Lang::Strings::NEW_VERSION) + version_info;
    display->SetChatMessage("system", message.c_str());

    board.SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
    audio_service_.Stop();
    vTaskDelay(pdMS_TO_TICKS(1000));

    bool upgrade_success = Ota::Upgrade(upgrade_url, [this, display](int progress, size_t speed) {
        char buffer[32];
        snprintf(buffer, sizeof(buffer), "%d%% %uKB/s", progress, speed / 1024);
        Schedule([display, message = std::string(buffer)]() {
            display->SetChatMessage("system", message.c_str());
        });
    });

    if (!upgrade_success) {
        // Upgrade failed, restart audio service and continue running
        ESP_LOGE(TAG,
                 "Firmware upgrade failed, restarting audio service and continuing operation...");
        audio_service_.Start();                              // Restart audio service
        board.SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);  // Restore power save level
        Alert(Lang::Strings::ERROR, Lang::Strings::UPGRADE_FAILED, "cancel",
              Lang::Sounds::OGG_EXCLAMATION);
        vTaskDelay(pdMS_TO_TICKS(3000));
        return false;
    } else {
        // Upgrade success, reboot immediately
        ESP_LOGI(TAG, "Firmware upgrade successful, rebooting...");
        display->SetChatMessage("system", "Upgrade successful, rebooting...");
        vTaskDelay(pdMS_TO_TICKS(1000));  // Brief pause to show message
        Reboot();
        return true;
    }
}

void Application::WakeWordInvoke(const std::string& wake_word) {
    if (!protocol_) {
        return;
    }

    auto state = GetDeviceState();
    if (protocol_ && protocol_->HasHalfDuplexPlayback() && state == kDeviceStateSpeaking)
        return;

    if (state == kDeviceStateIdle) {
        // May be called from outside the main task (e.g. board button
        // callbacks), so schedule the invocation instead of running it here
        Schedule([this, wake_word]() {
            if (GetDeviceState() == kDeviceStateIdle) {
                BeginWakeWordInvoke(wake_word);
            }
        });
    } else if (state == kDeviceStateNotifying) {
        Schedule([this, wake_word]() {
            if (GetDeviceState() == kDeviceStateNotifying) {
                StopNotification();
                BeginWakeWordInvoke(wake_word);
            }
        });
    } else if (state == kDeviceStateSpeaking) {
        Schedule([this]() { AbortSpeaking(kAbortReasonNone); });
    } else if (state == kDeviceStateListening) {
        if (protocol_->HasHalfDuplexPlayback())
            return;  // Activation is not a request to disconnect the session.
        Schedule([this]() {
            if (protocol_) {
                protocol_->CloseAudioChannel();
            }
        });
    }
}

bool Application::CanEnterSleepMode() {
    if (GetDeviceState() != kDeviceStateIdle) {
        return false;
    }

    if (protocol_ && protocol_->IsAudioChannelOpened()) {
        return false;
    }

    if (!audio_service_.IsIdle()) {
        return false;
    }

    // Now it is safe to enter sleep mode
    return true;
}

void Application::RegisterMcpBroadcastCallback(std::function<void(const std::string&)> callback) {
    mcp_broadcast_callback_ = std::move(callback);
}

void Application::SendMcpMessage(const std::string& payload) {
    // Always schedule to run in main task for thread safety
    Schedule([this, payload]() {
        if (protocol_) {
            protocol_->SendMcpMessage(payload);
        }
        if (mcp_broadcast_callback_) {
            mcp_broadcast_callback_(payload);
        }
    });
}

void Application::SetAecMode(AecMode mode) {
    aec_mode_ = mode;
    Schedule([this]() {
        auto& board = Board::GetInstance();
        auto display = board.GetDisplay();
        switch (aec_mode_) {
            case kAecOff:
                audio_service_.EnableDeviceAec(false);
                display->ShowNotification(Lang::Strings::RTC_MODE_OFF);
                break;
            case kAecOnServerSide:
                audio_service_.EnableDeviceAec(false);
                display->ShowNotification(Lang::Strings::RTC_MODE_ON);
                break;
            case kAecOnDeviceSide:
                audio_service_.EnableDeviceAec(true);
                display->ShowNotification(Lang::Strings::RTC_MODE_ON);
                break;
        }

        // If the AEC mode is changed, close the audio channel
        if (protocol_ && protocol_->IsAudioChannelOpened()) {
            protocol_->CloseAudioChannel();
        }
    });
}

void Application::PlaySound(const std::string_view& sound) { audio_service_.PlaySound(sound); }

void Application::ResetProtocol() {
    Schedule([this]() {
        if (GetDeviceState() == kDeviceStateNotifying) {
            StopNotification();
        }
        // Close audio channel if opened
        if (protocol_ && protocol_->IsAudioChannelOpened()) {
            protocol_->CloseAudioChannel();
        }
        // Reset protocol
        protocol_.reset();
    });
}

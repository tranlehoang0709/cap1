#include <esp_mac.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <wifi_manager.h>
#include "assets/lang_config.h"
#include "codecs/no_audio_codec.h"
#include "n16r8_speaker_pcm16.h"
#include "config.h"
#include "display/lcd_display.h"
#include "ili9341_init.h"
#include "provisioning_display.h"
#include "wifi_board.h"
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
#include "tls_diag.h"
#endif
#include "button.h"
#include "application.h"
#if CONFIG_AIVA_DEV_VOICE
#include "assets.h"
#include "local_connection.h"
#include "settings.h"
#include "usb_provision.h"
#include "local_time_sync.h"
#endif

#include <driver/spi_common.h>
#include <esp_lcd_ili9341.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>
#include <esp_log.h>
#include <array>

class Esp32S3N16R8TftBoard : public WifiBoard {
private:
    Button boot_button_{GPIO_NUM_0, false, 5000};
    int64_t boot_press_start_us_ = 0;
    LcdDisplay* display_ = nullptr;

    void InitializeDisplay() {
        gpio_config_t pins = {};
        pins.pin_bit_mask = (1ULL << DISPLAY_DC_PIN) | (1ULL << DISPLAY_RST_PIN) |
                            (1ULL << DISPLAY_CS_PIN) | (1ULL << DISPLAY_BACKLIGHT_PIN);
        pins.mode = GPIO_MODE_OUTPUT;
        pins.pull_up_en = GPIO_PULLUP_DISABLE;
        pins.pull_down_en = GPIO_PULLDOWN_DISABLE;
        pins.intr_type = GPIO_INTR_DISABLE;
        ESP_ERROR_CHECK(gpio_config(&pins));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_DC_PIN, 0));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_BACKLIGHT_PIN, 0));
        ESP_ERROR_CHECK(gpio_set_direction(DISPLAY_CS_PIN, GPIO_MODE_OUTPUT));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_CS_PIN, 1));
        ESP_ERROR_CHECK(gpio_set_direction(DISPLAY_RST_PIN, GPIO_MODE_OUTPUT));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_RST_PIN, 1));
        spi_bus_config_t bus_config = {};
        bus_config.mosi_io_num = DISPLAY_MOSI_PIN;
        bus_config.miso_io_num = GPIO_NUM_NC;
        bus_config.sclk_io_num = DISPLAY_CLK_PIN;
        bus_config.quadwp_io_num = GPIO_NUM_NC;
        bus_config.quadhd_io_num = GPIO_NUM_NC;
        bus_config.max_transfer_sz = DISPLAY_WIDTH * DISPLAY_HEIGHT * sizeof(uint16_t);
        ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus_config, SPI_DMA_CH_AUTO));

        esp_lcd_panel_io_handle_t panel_io = nullptr;
        esp_lcd_panel_handle_t panel = nullptr;
        esp_lcd_panel_io_spi_config_t io_config = {};
        io_config.cs_gpio_num = GPIO_NUM_NC;  // Dedicated bus: retain the tested continuous CS.
        io_config.dc_gpio_num = DISPLAY_DC_PIN;
        io_config.spi_mode = DISPLAY_SPI_MODE;
        io_config.pclk_hz = DISPLAY_SPI_CLOCK_HZ;
        io_config.trans_queue_depth = 10;
        io_config.lcd_cmd_bits = 8;
        io_config.lcd_param_bits = 8;
        ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI2_HOST, &io_config, &panel_io));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_CS_PIN, 0));

        // Match the working diagnostic: reset only after SPI/DC are stable
        // and the dedicated display is selected.
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_DC_PIN, 0));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_RST_PIN, 1));
        vTaskDelay(pdMS_TO_TICKS(20));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_RST_PIN, 0));
        vTaskDelay(pdMS_TO_TICKS(100));
        ESP_ERROR_CHECK(gpio_set_level(DISPLAY_RST_PIN, 1));
        vTaskDelay(pdMS_TO_TICKS(150));

        esp_lcd_panel_dev_config_t panel_config = {};
        panel_config.reset_gpio_num = GPIO_NUM_NC;  // Reset above uses tested timing.
        panel_config.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR;
        panel_config.bits_per_pixel = 16;
        ili9341_vendor_config_t vendor_config = {};
        vendor_config.init_cmds = kTestedIli9341Init;
        vendor_config.init_cmds_size = sizeof(kTestedIli9341Init) / sizeof(kTestedIli9341Init[0]);
        panel_config.vendor_config = &vendor_config;
        ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(panel_io, &panel_config, &panel));
        ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
        ESP_ERROR_CHECK(esp_lcd_panel_invert_color(panel, false));
        ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(panel, DISPLAY_SWAP_XY));
        ESP_ERROR_CHECK(esp_lcd_panel_mirror(panel, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y));

        // Temporary hardware diagnostic: isolate panel transfers from LVGL.
        GetBacklight()->SetBrightness(75);
        std::array<uint16_t, DISPLAY_WIDTH> red_row;
        red_row.fill(0x00F8);  // RGB565 red, MSB first on the wire.
        ESP_LOGI("TFT_DIAG", "Driver red frame before LVGL: 5 seconds");
        for (int y = 0; y < DISPLAY_HEIGHT; ++y) {
            ESP_ERROR_CHECK(
                esp_lcd_panel_draw_bitmap(panel, 0, y, DISPLAY_WIDTH, y + 1, red_row.data()));
            ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(panel_io, -1, nullptr, 0));
        }
        vTaskDelay(pdMS_TO_TICKS(5000));
        ESP_LOGI("TFT_DIAG", "Starting shared LVGL display");
        display_ =
            new N16R8Display(panel_io, panel, DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_OFFSET_X,
                             DISPLAY_OFFSET_Y, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY);
    }

public:
    void StartNetwork() override {
        // Initialize only this board's manager profile before the common startup.
        WifiManagerConfig config;
        config.ssid_prefix = "Xiaozhi";
        config.language = Lang::CODE;
        config.show_ota_config = true;
        config.show_sleep_config = true;
        config.ap_password = "xiaozhis";
        uint8_t mac[6];
        if (esp_read_mac(mac, ESP_MAC_WIFI_STA) == ESP_OK) {
            char hostname[32];
            snprintf(hostname, sizeof(hostname), "%s-%02X%02X", config.ssid_prefix.c_str(), mac[4],
                     mac[5]);
            config.station_hostname = hostname;
        }
        if (!WifiManager::GetInstance().Initialize(config)) {
            ESP_LOGE("N16R8", "Wi-Fi manager initialization failed");
            return;
        }
#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC
        n16r8diag::Register();
#endif
#if CONFIG_AIVA_DEV_VOICE && !CONFIG_AIVA_LAN_BOOTSTRAP
        n16r8::RegisterLocalTimeSync();
#endif
        WifiBoard::StartNetwork();
    }

    Esp32S3N16R8TftBoard() {
#if CONFIG_AIVA_DEV_VOICE
        // Private new-device profile; does not alter any old board or protocol.
        Settings connection("websocket", true);
        if (connection.GetString("url").empty()) {
            connection.SetString("url", N16R8_LOCAL_URL);
            connection.SetInt("version", 1);
        }
        // Device proof is provisioned separately into NVS. Never overwrite it
        // or a deployed endpoint from build-time defaults on every boot.
#endif
        InitializeDisplay();
        GetBacklight()->RestoreBrightness();
#if CONFIG_AIVA_DEV_VOICE
        N16R8UsbProvision();
#endif
        boot_button_.OnPressDown([this] {
            boot_press_start_us_ = esp_timer_get_time();
        });
        boot_button_.OnClick([this] {
            // Legacy behavior: holds >= 1.5 s never toggled chat.
            int64_t held_ms = (esp_timer_get_time() - boot_press_start_us_) / 1000;
            if (held_ms >= 1500) {
                ESP_LOGI("N16R8", "BOOT: click ignored (held %lld ms)", (long long)held_ms);
                return;
            }
            ESP_LOGI("N16R8", "BOOT: toggle chat");
            Application::GetInstance().ToggleChatState();
        });
        boot_button_.OnLongPress([this] {
            auto& app = Application::GetInstance();
            if (app.GetDeviceState() != kDeviceStateIdle) {
                ESP_LOGI("N16R8", "BOOT: long press ignored (device not idle)");
                return;
            }
            ESP_LOGI("N16R8", "BOOT: long press, entering Wi-Fi config mode");
            app.Schedule([this] {
                EnterWifiConfigMode();
            });
        });
    }

    AudioCodec* GetAudioCodec() override {
#if CONFIG_AIVA_DEV_VOICE
        // The local profile skips the shared OTA/assets check. Load the
        // already-flashed speech models before AudioService initializes.
        static const bool assets_loaded = [] {
            auto& assets = Assets::GetInstance();
            if (!assets.partition_valid() || !assets.Apply(true)) {
                ESP_LOGE("N16R8", "Local speech assets are unavailable");
                return false;
            }
            return true;
        }();
        (void)assets_loaded;
#endif
        // Reuse the existing PCM16 path; its I2S wire slots are 32-bit.
        // INMP441 L/R is tied to GND, so explicitly select the left RX slot.
        static N16R8SpeakerPcm16Codec codec(AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE,
                                         AUDIO_I2S_SPK_GPIO_BCLK, AUDIO_I2S_SPK_GPIO_LRCK,
                                         AUDIO_I2S_SPK_GPIO_DOUT, I2S_STD_SLOT_LEFT,
                                         AUDIO_I2S_MIC_GPIO_SCK, AUDIO_I2S_MIC_GPIO_WS,
                                         AUDIO_I2S_MIC_GPIO_DIN, I2S_STD_SLOT_LEFT, 16);
        return &codec;
    }

    Display* GetDisplay() override { return display_; }

    Backlight* GetBacklight() override {
        static PwmBacklight backlight(DISPLAY_BACKLIGHT_PIN, DISPLAY_BACKLIGHT_OUTPUT_INVERT);
        return &backlight;
    }
};

DECLARE_BOARD(Esp32S3N16R8TftBoard);

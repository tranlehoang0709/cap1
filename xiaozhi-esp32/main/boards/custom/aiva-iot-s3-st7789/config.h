
#ifndef AIVA_IOT_S3_ST7789_CONFIG_H
#define AIVA_IOT_S3_ST7789_CONFIG_H

#include <driver/gpio.h>

// ========== AUDIO ==========
// I2S microphone
#define AUDIO_INPUT_SAMPLE_RATE 16000
#define AUDIO_OUTPUT_SAMPLE_RATE 24000
#define AUDIO_I2S_METHOD_SIMPLEX

#define AUDIO_I2S_MIC_GPIO_WS  GPIO_NUM_4
#define AUDIO_I2S_MIC_GPIO_SCK GPIO_NUM_5
#define AUDIO_I2S_MIC_GPIO_DIN GPIO_NUM_6

// NS4168 speaker amplifier
#define AUDIO_I2S_SPK_GPIO_DOUT GPIO_NUM_7
#define AUDIO_I2S_SPK_GPIO_BCLK GPIO_NUM_15
#define AUDIO_I2S_SPK_GPIO_LRCK GPIO_NUM_16

// ========== BUTTONS ==========
// Verified on the user's ESP32-S3: BOOT pressed=0, released=1 (ROM input read).
// P0 is RESET/EN, not this button. Preserve the ROM boot strap at power-on.
#define BOOT_BUTTON_GPIO        GPIO_NUM_0
#define TOUCH_BUTTON_GPIO       GPIO_NUM_NC
#define VOLUME_UP_BUTTON_GPIO   GPIO_NUM_NC
#define VOLUME_DOWN_BUTTON_GPIO GPIO_NUM_NC
#define BUILTIN_LED_GPIO        GPIO_NUM_NC

// ========== LCD ST7789 ==========
#define LCD_TYPE_ST7789_SERIAL

#define DISPLAY_MOSI_PIN      GPIO_NUM_41
#define DISPLAY_CLK_PIN       GPIO_NUM_42
#define DISPLAY_DC_PIN        GPIO_NUM_1
#define DISPLAY_RST_PIN       GPIO_NUM_2
#define DISPLAY_BACKLIGHT_PIN GPIO_NUM_17
#define DISPLAY_CS_PIN        GPIO_NUM_NC

#define DISPLAY_WIDTH  240
#define DISPLAY_HEIGHT 240

#define DISPLAY_SPI_MODE 3

#define DISPLAY_MIRROR_X false
#define DISPLAY_MIRROR_Y false
#define DISPLAY_SWAP_XY false

#define DISPLAY_INVERT_COLOR true
#define DISPLAY_RGB_ORDER LCD_RGB_ELEMENT_ORDER_RGB

#define DISPLAY_OFFSET_X 0
#define DISPLAY_OFFSET_Y 0

#define DISPLAY_BACKLIGHT_OUTPUT_INVERT false

#endif

#pragma once

#include <esp_lcd_ili9341.h>

// Command bytes and delays transcribed from the supplied working TFT test.
static const ili9341_lcd_init_cmd_t kTestedIli9341Init[] = {
    {0x01, nullptr, 0, 150},
    {0xEF, "\x03\x80\x02", 3, 0},
    {0xCF, "\x00\xC1\x30", 3, 0},
    {0xED, "\x64\x03\x12\x81", 4, 0},
    {0xE8, "\x85\x00\x78", 3, 0},
    {0xCB, "\x39\x2C\x00\x34\x02", 5, 0},
    {0xF7, "\x20", 1, 0},
    {0xEA, "\x00\x00", 2, 0},
    {0xC0, "\x23", 1, 0},
    {0xC1, "\x10", 1, 0},
    {0xC5, "\x3E\x28", 2, 0},
    {0xC7, "\x86", 1, 0},
    {0x36, "\x48", 1, 0},
    {0x3A, "\x55", 1, 0},
    {0xB1, "\x00\x18", 2, 0},
    {0xB6, "\x08\x82\x27", 3, 0},
    {0xF2, "\x00", 1, 0},
    {0x26, "\x01", 1, 0},
    {0xE0, "\x0F\x31\x2B\x0C\x0E\x08\x4E\xF1\x37\x07\x10\x03\x0E\x09\x00", 15, 0},
    {0xE1, "\x00\x0E\x14\x03\x11\x07\x31\xC1\x48\x08\x0F\x0C\x31\x36\x0F", 15, 0},
    {0x20, nullptr, 0, 0},
    {0x11, nullptr, 0, 150},
    {0x29, nullptr, 0, 100},
};

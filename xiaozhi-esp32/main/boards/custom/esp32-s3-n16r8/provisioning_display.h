#pragma once

// Same screens as the ST7789 board (idle dog, status bar with the network name, Wi-Fi setup).
// The layout follows the panel size, so this 240x320 board needs no copy of it.
#include "../aiva-iot-s3-st7789/provisioning_display.h"

using N16R8Display = AivaSetupDisplay;

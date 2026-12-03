"""Board discovery and configuration isolation; no claim of hardware validation."""
import contextlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
BOARD = "custom/esp32-s3-n16r8"
NAME = "esp32-s3-n16r8-tft-inmp441-max98357a"
SYMBOL = "CONFIG_BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A"
SPEC = importlib.util.spec_from_file_location("n16r8_build", ROOT / "scripts/build.py")
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


class N16R8BoardTests(unittest.TestCase):
    def test_tested_tft_initialization_contract(self):
        header = (ROOT / "main/boards" / BOARD / "ili9341_init.h").read_text()
        commands = re.findall(r"\{(0x[0-9A-Fa-f]+),", header)
        self.assertEqual([int(c, 16) for c in commands], [
            0x01, 0xEF, 0xCF, 0xED, 0xE8, 0xCB, 0xF7, 0xEA,
            0xC0, 0xC1, 0xC5, 0xC7, 0x36, 0x3A, 0xB1, 0xB6,
            0xF2, 0x26, 0xE0, 0xE1, 0x20, 0x11, 0x29])
        self.assertIn(r'"\x48"', header)  # Tested MADCTL: MX + BGR.
        self.assertIn(r'"\x55"', header)  # RGB565.
        self.assertIn('{0x11, nullptr, 0, 150}', header)

    def test_discovery_and_round_trip_selection_keep_old_identities(self):
        variants = build._collect_variants(idf_version=(6, 0, 2))
        new = next(v for v in variants if v["board"] == BOARD)
        self.assertEqual(new["config"], SYMBOL)
        self.assertEqual(new["target"], "esp32s3")
        config = json.loads((ROOT / "main/boards" / BOARD / "config.json").read_text())
        for old_board in ("custom/xiaozhi-s3-tft", "custom/aiva-iot-s3-st7789"):
            old = next(v for v in variants if v["board"] == old_board)
            self.assertNotEqual(new["full_name"], old["full_name"])
            for previous, selected, options in (
                (old["config"], SYMBOL, config["builds"][0]["sdkconfig_append"]),
                (SYMBOL, old["config"], [old["config"] + "=y"]),
            ):
                with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
                    original = previous + "=y\n"
                    Path("sdkconfig").write_text(original)
                    selected_name = NAME if selected == SYMBOL else old["name"]
                    with mock.patch.object(build, "_run_idf") as run_idf:
                        build._configure_build("esp32s3", options, selected_name, False)
                    self.assertIn("-DBOARD_NAME=" + selected_name, run_idf.call_args.args)
                    fragment = Path("build/xiaozhi-build.sdkconfig.defaults").read_text()
                    self.assertIn(selected + "=y", fragment)
                    self.assertNotIn(previous + "=y", fragment)
                    self.assertEqual(Path("sdkconfig.old").read_text(), original)

    def test_wiring_has_no_gpio_conflicts_and_matches_supplied_hardware(self):
        header = (ROOT / "main/boards" / BOARD / "config.h").read_text()
        pins = dict(re.findall(r"#define\s+(\w+)\s+GPIO_NUM_(\d+)", header))
        self.assertEqual(len(pins), len(set(pins.values())))
        self.assertEqual(pins, {
            "AUDIO_I2S_MIC_GPIO_WS": "4", "AUDIO_I2S_MIC_GPIO_SCK": "5",
            "AUDIO_I2S_MIC_GPIO_DIN": "6", "AUDIO_I2S_SPK_GPIO_DOUT": "7",
            "AUDIO_I2S_SPK_GPIO_BCLK": "15", "AUDIO_I2S_SPK_GPIO_LRCK": "16",
            "DISPLAY_CLK_PIN": "21", "DISPLAY_MOSI_PIN": "47",
            "DISPLAY_DC_PIN": "40", "DISPLAY_CS_PIN": "41",
            "DISPLAY_RST_PIN": "45", "DISPLAY_BACKLIGHT_PIN": "42",
        })

    def test_effective_memory_defaults_fit_n16r8(self):
        lines = []
        for filename in ("sdkconfig.defaults", "sdkconfig.defaults.esp32s3"):
            lines.extend(line for line in (ROOT / filename).read_text().splitlines()
                         if line.startswith("CONFIG_"))
        config = json.loads((ROOT / "main/boards" / BOARD / "config.json").read_text())
        lines.extend(config["builds"][0]["sdkconfig_append"])
        effective = build._sdkconfig_assignments(build._merge_sdkconfig_options([], lines))
        for key in ("CONFIG_ESPTOOLPY_FLASHSIZE_16MB", "CONFIG_SPIRAM",
                    "CONFIG_SPIRAM_MODE_OCT", "CONFIG_SPIRAM_SPEED_80M"):
            self.assertEqual(effective[key], "y")
        partition = effective["CONFIG_PARTITION_TABLE_CUSTOM_FILENAME"].strip('"')
        self.assertEqual(partition, "partitions/v2/16m.csv")
        self.assertTrue((ROOT / partition).is_file())


if __name__ == "__main__":
    unittest.main()

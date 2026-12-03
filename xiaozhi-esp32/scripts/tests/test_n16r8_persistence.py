from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]

class Persistence(unittest.TestCase):
    def test_constructor_does_not_overwrite_provisioned_connection(self):
        source = (ROOT/'main/boards/custom/esp32-s3-n16r8/esp32_s3_n16r8_tft_board.cc').read_text(encoding='utf-8')
        self.assertNotIn('connection.SetString("token", N16R8_LOCAL_TOKEN)', source)
        self.assertIn('connection.GetString("url").empty()', source)

    def test_n16r8_sends_provisioned_proof(self):
        source = (ROOT/'main/protocols/websocket_protocol.cc').read_text(encoding='utf-8')
        self.assertIn('CONFIG_AIVA_LAN_BOOTSTRAP || CONFIG_BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A', source)

    def test_physical_provisioning_does_not_echo_secrets(self):
        source=(ROOT/'main/boards/custom/esp32-s3-n16r8/usb_provision.h').read_text(encoding='utf-8')
        self.assertIn('N16R8_PROOF_SAVED',source)
        self.assertNotIn('credential.c_str()',source)
        self.assertNotIn('command.c_str()',source)

if __name__ == '__main__':
    unittest.main()

"""Source-level security regression checks for the SD1/SD2 Wi-Fi portal."""

from pathlib import Path
import json
import re
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]
FW = ROOT
COMPONENT = FW / "aiva-components" / "esp-wifi-connect"


class SecureWifiProvisioningSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ap = (COMPONENT / "wifi_configuration_ap.cc").read_text(encoding="utf-8")
        cls.manager = (COMPONENT / "wifi_manager.cc").read_text(encoding="utf-8")
        cls.manager_header = (COMPONENT / "include" / "wifi_manager.h").read_text(encoding="utf-8")
        cls.ssid = (COMPONENT / "ssid_manager.cc").read_text(encoding="utf-8")
        cls.manifest = (FW / "main" / "idf_component.yml").read_text(encoding="utf-8")
        cls.html = (COMPONENT / "assets" / "wifi_configuration.html").read_text(encoding="utf-8")
        cls.board = (FW / "main" / "boards" / "common" / "wifi_board.cc").read_text(encoding="utf-8")

    def test_portal_accepts_only_ap_ipv4_and_its_dual_stack_mapping(self):
        guard = self.ap.split("config.open_fn =", 1)[1].split("httpd_start(", 1)[0]
        self.assertIn("sockaddr_storage", guard)
        self.assertIn('inet_addr("192.168.4.1")', guard)
        self.assertIn("AF_INET6", guard)
        self.assertIn("0xff, 0xff, 192, 168, 4, 1", guard)
        self.assertIn("sizeof(mapped_ap)", guard)
        self.assertTrue(guard.strip().endswith("return ESP_FAIL;\n    };\n    ESP_ERROR_CHECK("))

    def test_component_manager_uses_repo_override(self):
        self.assertRegex(self.manifest, r"78/esp-wifi-connect:\s*\n\s*override_path:\s*\.\./aiva-components/esp-wifi-connect")

    def test_ap_is_configured_wpa2_before_start_and_never_open(self):
        self.assertNotIn("WIFI_AUTH_OPEN", self.ap)
        config = self.ap.index("wifi_config.ap.authmode = WIFI_AUTH_WPA2_PSK")
        set_config = self.ap.index("esp_wifi_set_config(WIFI_IF_AP, &wifi_config)")
        start = self.ap.index("esp_wifi_start()", set_config)
        self.assertLess(config, set_config)
        self.assertLess(set_config, start)
        self.assertIn("ap_password_.size() < 8 || ap_password_.size() > 63", self.ap)

    def test_empty_password_gets_random_per_session_secret(self):
        generation = self.manager.index("esp_fill_random(random, sizeof(random))")
        self.assertLess(generation, self.manager.index("config_ap_->SetApPassword(config_.ap_password)"))
        self.assertIn("mbedtls_platform_zeroize(random, sizeof(random))", self.manager)
        self.assertIn("Temporary AP password: ", self.board)
        self.assertNotRegex(self.board, r"ESP_LOG[DIWE]\([^\n]*GetApPassword")

    def test_submit_requires_one_time_token_and_limits_attempts(self):
        self.assertIn('"X-Provisioning-Token"', self.ap)
        self.assertIn("ConstantTimeTokenMatch", self.ap)
        self.assertIn("this_->session_token_ = NewSessionToken()", self.ap)
        self.assertIn("this_->submit_attempts_ > 10", self.ap)
        self.assertIn("X-Provisioning-Token", self.html)
        self.assertIn("session.token", self.html)

    def test_credentials_are_not_logged_and_buffers_are_cleared(self):
        # These component log statements must never interpolate Wi-Fi passwords.
        logs = re.findall(r"ESP_LOG[DIWE]\([^;]*\);", self.ap, re.S)
        self.assertFalse(any(re.search(r"password[^\n]*%s|%s[^\n]*password", log, re.I) for log in logs))
        self.assertIn("mbedtls_platform_zeroize(buf, buf_len + 1)", self.ap)
        self.assertIn("mbedtls_platform_zeroize(password_str.data(), password_str.size())", self.ap)
        self.assertIn("payload.password = '';", self.html)
        self.assertIn("document.getElementById('password').value = '';", self.html)

    def test_sd1_sd2_refuse_plaintext_nvs_save(self):
        guard = self.ssid.index("CONFIG_AIVA_SECURE_WIFI_PROVISIONING")
        refused = self.ssid.index("return false;", guard)
        persist = self.ssid.index("SaveToNvs();", refused)
        self.assertLess(guard, refused)
        self.assertLess(refused, persist)
        self.assertIn("CONFIG_NVS_ENCRYPTION", self.ssid)

    def test_profiles_keep_boot_input_and_separate_reset(self):
        sd1 = (FW / "main" / "boards" / "custom" / "xiaozhi-s3-tft" / "config.h").read_text(encoding="utf-8")
        sd2 = (FW / "main" / "boards" / "custom" / "aiva-iot-s3-st7789" / "config.h").read_text(encoding="utf-8")
        self.assertRegex(sd1, r"BOOT_BUTTON_GPIO\s+GPIO_NUM_0")
        self.assertRegex(sd2, r"BOOT_BUTTON_GPIO\s+GPIO_NUM_0")

    def test_portal_has_wait_connect_success_and_failure_states(self):
        for state in ("Waiting for Wi-Fi setup", "Connecting", "Connected", "Failed"):
            self.assertTrue(state in self.html or state in self.board, state)

    def test_failed_wifi_attempt_does_not_persist_credentials_and_stop_cleans_secrets(self):
        failed_connect = self.ap.index("if (!this_->ConnectToWifi(ssid_str, password_str))")
        save = self.ap.index("const bool saved = this_->Save(ssid_str, password_str)")
        self.assertLess(failed_connect, save)
        self.assertIn("void WifiConfigurationAp::Stop()", self.ap)
        stop = self.ap.index("void WifiConfigurationAp::Stop()")
        stop_body = self.ap[stop:]
        self.assertIn("httpd_stop(server_)", stop_body)
        self.assertIn("dns_server_->Stop()", stop_body)
        self.assertIn("mbedtls_platform_zeroize(ap_password_.data()", stop_body)
        self.assertIn("mbedtls_platform_zeroize(session_token_.data()", stop_body)
        self.assertIn("mbedtls_platform_zeroize(config_.ap_password.data()", self.manager)

    def test_ap_password_is_not_persisted_in_manager_config(self):
        # It is generated per provisioning session and erased when the AP stops.
        self.assertIn("std::string ap_password", self.manager_header)
        self.assertIn("config_.ap_password.clear()", self.manager)
        self.assertIn("std::string WifiManager::GetApPassword() const", self.manager)

    # Every endpoint guarded by AuthorizeMutation must be called the way it checks.
    def test_saved_priority_decides_which_network_is_joined(self):
        station = (COMPONENT / "wifi_station.cc").read_text(encoding="utf-8")
        scan = station.split("void WifiStation::HandleScanResult()", 1)[1]
        scan = scan.split("void WifiStation::StartConnect()", 1)[0]
        self.assertIn("std::stable_sort(connect_queue_.begin()", scan)
        self.assertLess(scan.index("std::stable_sort(connect_queue_"), scan.rindex("StartConnect();"))

    def test_network_entered_again_moves_to_the_front(self):
        add = self.ssid.split("bool SsidManager::AddSsid", 1)[1]
        add = add.split("void SsidManager::RemoveSsid", 1)[0]
        self.assertIn("std::rotate(ssid_list_.begin()", add)

    def test_done_page_leaves_setup_with_the_session_token(self):
        done = (COMPONENT / "assets" / "wifi_configuration_done.html").read_text(encoding="utf-8")
        script = done.split("<script>", 1)[1].split("</script>", 1)[0]
        calls = self._page_requests(
            "let load; const window = {addEventListener: (name, run) => { load = run; }, location: {search: ''}};\n"
            "const document = {getElementById: () => ({})}; const setTimeout = (run) => run();\n"
            + script + "\nawait load();")
        self.assertIn({"url": "/exit", "method": "POST", "token": "t" * 32}, calls)

    def test_saved_network_and_advanced_requests_carry_the_session_token(self):
        def function(name):
            start = re.search(r"(async )?function %s\(" % name, self.html).start()
            depth = 0
            # The body brace, not the "{}" of a default argument.
            for index in range(self.html.index(") {", start) + 2, len(self.html)):
                depth += {"{": 1, "}": -1}.get(self.html[index], 0)
                if depth == 0:
                    return self.html[start:index + 1]
            raise AssertionError(name)

        names = ["deleteItem", "setDefaultItem"]
        if "function protectedFetch(" in self.html:
            names.insert(0, "protectedFetch")
        calls = self._page_requests(
            "const loadSavedList = () => {};\n" + "\n".join(function(name) for name in names)
            + "\ndeleteItem({}, 1); setDefaultItem({}, 2);")
        for url in ("/saved/delete?index=1", "/saved/set_default?index=2"):
            self.assertIn({"url": url, "method": "POST", "token": "t" * 32}, calls)
        self.assertIn("protectedFetch('/advanced/submit'", self.html)

    def _page_requests(self, script):
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is not installed")
        harness = (
            "const calls = [];\n"
            "const fetch = async (url, options = {}) => {\n"
            "  if (url !== '/session') calls.push({url, method: options.method || 'GET',\n"
            "      token: (options.headers || {})['X-Provisioning-Token'] || null});\n"
            "  return {ok: true, json: async () => url === '/session' ? {token: 't'.repeat(32)} : {success: true}};\n"
            "};\n"
            "(async () => {\n" + script +
            "\nawait new Promise((done) => process.nextTick(() => setImmediate(done)));\n"
            "console.log(JSON.stringify(calls));\n})();\n")
        result = subprocess.run([node, "-"], input=harness, capture_output=True, text=True,
                                encoding="utf-8", check=True, timeout=30)
        return json.loads(result.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    unittest.main()

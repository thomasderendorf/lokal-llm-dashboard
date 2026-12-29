from pathlib import Path
import re
import unittest


SENDER_TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "windows"
    / "start-server-windows.bat"
)


class WindowsSenderTests(unittest.TestCase):
    def test_template_contains_no_site_specific_data(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        for forbidden in ("papa", "Papa", ".example.bat"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)
        for label, pattern in (
            ("64-stelliger Zertifikats-Fingerabdruck", r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])"),
            ("LAN-IP-Adresse", r"(?<![\d.])192\.168\.\d+\.\d+(?![\d.])"),
            ("fest codierter Pfad ausserhalb von C:", r"(?<!\w)[D-Z]:\\[^\s\"']+"),
        ):
            with self.subTest(pattern=label):
                self.assertIsNone(re.search(pattern, source))

    def test_certificate_pin_is_loaded_from_local_configuration(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        self.assertIn(
            "public static readonly RemoteCertificateValidationCallback Callback = Validate;",
            source,
        )
        self.assertIn(
            "private static volatile string expectedSha256;",
            source,
        )
        self.assertIn(
            "[LldDashboardCertificatePin]::SetExpectedSha256($expectedPin)",
            source,
        )
        self.assertIn(
            "[Net.ServicePointManager]::ServerCertificateValidationCallback = "
            "[LldDashboardCertificatePin]::Callback",
            source,
        )
        self.assertIn("$expectedPin = $env:LLD_CERTIFICATE_SHA256", source)
        self.assertNotIn(
            "[Net.ServicePointManager]::ServerCertificateValidationCallback = {",
            source,
        )

    def test_configure_determines_pin_dynamically_and_keeps_values_on_enter(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        self.assertIn('if exist "%LLD_CONFIG_FILE%" call "%LLD_CONFIG_FILE%"', source)
        self.assertIn("function Read-ConfigValue(", source)
        self.assertIn(
            "if ([string]::IsNullOrWhiteSpace($answer)) { return $fallback }",
            source,
        )
        self.assertIn("$secure.Length -gt 0", source)
        self.assertIn("function Get-DashboardCertificateSha256(", source)
        self.assertIn("AuthenticateAsClient($uri.Host)", source)
        self.assertIn("[IO.File]::WriteAllLines($configFile, $lines, [Text.Encoding]::ASCII)", source)
        self.assertIn(r"Join-Path $env:LOCALAPPDATA 'lokal-llm-dashboard'", source)
        self.assertIn("'push-token.dpapi'", source)

    def test_configure_writes_one_set_line_per_variable(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")
        block = source.split("$lines = @(\n", 1)[1].split("\n  )", 1)[0]
        entries = [line.strip() for line in block.splitlines() if line.strip()]
        set_entries = [entry for entry in entries if 'set "LLD_' in entry]

        self.assertEqual(len(set_entries), 13)
        for index, entry in enumerate(set_entries):
            with self.subTest(entry=entry):
                self.assertTrue(entry.startswith('(\'set "LLD_'), entry)
                suffix = "')," if index < len(set_entries) - 1 else "')"
                self.assertTrue(entry.endswith(suffix), entry)

    def test_taskkill_is_enabled_by_default_and_can_be_disabled(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        self.assertIn("if ($env:LLD_KILL_BEFORE_START) { $env:LLD_KILL_BEFORE_START } else { '1' }", source)
        self.assertIn('if /I not "%LLD_KILL_BEFORE_START%"=="0" (', source)
        self.assertIn("taskkill /IM llama-server.exe /F", source)

    def test_sender_prioritizes_generation_and_skips_blank_log_lines(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        generating = source.index(
            "elseif ($null -ne $decoded -and $decoded -gt 0) { 'generating' }"
        )
        prefill = source.index(
            "elseif ($null -ne $prompt -and $null -ne $done -and $done -lt $prompt) "
            "{ 'prefill' }"
        )
        self.assertLess(generating, prefill)
        self.assertIn(
            "if ([string]::IsNullOrWhiteSpace($line)) { continue }",
            source,
        )


if __name__ == "__main__":
    unittest.main()

from pathlib import Path
import unittest


SENDER_TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "windows"
    / "start-server-papa.example.bat"
)


class WindowsSenderTests(unittest.TestCase):
    def test_certificate_pin_uses_thread_safe_dotnet_callback(self):
        source = SENDER_TEMPLATE.read_text(encoding="utf-8")

        self.assertIn(
            "public static readonly RemoteCertificateValidationCallback Callback = Validate;",
            source,
        )
        self.assertIn(
            "[Net.ServicePointManager]::ServerCertificateValidationCallback = "
            "[LldDashboardCertificatePin]::Callback",
            source,
        )
        self.assertIn(
            "C7529F60CDBFF2FF2B9417DFD9C96EB877C25D80C159DF92763A58822A3BC601",
            source,
        )
        self.assertNotIn(
            "[Net.ServicePointManager]::ServerCertificateValidationCallback = {",
            source,
        )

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

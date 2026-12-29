import unittest

from dashboard.syslog import decode_octet_counted, parse_syslog


class SyslogTests(unittest.TestCase):
    def test_rfc5424_message_preserves_original_line(self):
        raw = "<134>1 2026-12-29T09:00:00Z llm-windows-01 llama-server 42 - - slot 0: generating"
        message = parse_syslog(raw)
        self.assertEqual(message.hostname, "llm-windows-01")
        self.assertEqual(message.app_name, "llama-server")
        self.assertEqual(message.severity, 6)
        self.assertEqual(message.message, "slot 0: generating")
        self.assertEqual(message.raw, raw)
        self.assertEqual(message.event_time, "2026-12-29T09:00:00Z")

    def test_unknown_format_is_kept_as_message(self):
        message = parse_syslog("raw llama output")
        self.assertEqual(message.hostname, "unknown")
        self.assertEqual(message.message, "raw llama output")

    def test_octet_counting_waits_for_full_frame(self):
        frame = b"<134>1 x host app 1 - - hello"
        buffer = bytearray(str(len(frame)).encode() + b" " + frame[:5])
        self.assertEqual(decode_octet_counted(buffer), [])
        buffer.extend(frame[5:])
        self.assertEqual(decode_octet_counted(buffer), [frame.decode()])

    def test_newline_frame_fallback(self):
        buffer = bytearray(b"raw line\n")
        self.assertEqual(decode_octet_counted(buffer), ["raw line"])


if __name__ == "__main__":
    unittest.main()

from dataclasses import dataclass
import re


RFC5424 = re.compile(
    r"^<(?P<pri>\d{1,3})>1\s+(?P<timestamp>\S+)\s+(?P<host>\S+)\s+"
    r"(?P<app>\S+)\s+(?P<proc>\S+)\s+(?P<msgid>\S+)\s+(?P<structured>(?:-|\[.*?\]))(?:\s(?P<msg>.*))?$"
)
RFC3164 = re.compile(
    r"^<(?P<pri>\d{1,3})>(?:(?P<timestamp>\w{3}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+)?"
    r"(?P<host>\S+)\s+(?P<app>[^:\[]+)(?:\[\d+\])?:\s?(?P<msg>.*)$"
)


@dataclass(frozen=True)
class SyslogMessage:
    hostname: str
    app_name: str | None
    severity: int | None
    message: str
    raw: str
    event_time: str | None = None


def parse_syslog(raw: str) -> SyslogMessage:
    line = raw.strip("\r\n")
    match = RFC5424.match(line)
    if match:
        priority = int(match.group("pri"))
        return SyslogMessage(
            hostname=match.group("host"),
            app_name=match.group("app"),
            severity=priority % 8,
            message=match.group("msg") or "",
            raw=line,
            event_time=match.group("timestamp"),
        )
    match = RFC3164.match(line)
    if match:
        priority = int(match.group("pri"))
        return SyslogMessage(
            hostname=match.group("host"),
            app_name=match.group("app").strip(),
            severity=priority % 8,
            message=match.group("msg") or "",
            raw=line,
            event_time=match.group("timestamp"),
        )
    return SyslogMessage(
        hostname="unknown",
        app_name=None,
        severity=None,
        message=line,
        raw=line,
    )


def decode_octet_counted(buffer: bytearray) -> list[str]:
    """Decode RFC 6587 octet-counted frames, retaining incomplete bytes."""
    messages: list[str] = []
    while buffer:
        separator = buffer.find(b" ")
        if separator < 0:
            break
        prefix = bytes(buffer[:separator])
        if not prefix.isdigit():
            # Development fallback for newline-framed senders.
            newline = buffer.find(b"\n")
            if newline < 0:
                break
            frame = bytes(buffer[:newline])
            del buffer[: newline + 1]
        else:
            size = int(prefix)
            start = separator + 1
            end = start + size
            if size > 1_048_576:
                if end <= len(buffer):
                    del buffer[:end]
                else:
                    buffer.clear()
                continue
            if len(buffer) < end:
                break
            frame = bytes(buffer[start:end])
            del buffer[:end]
        if frame:
            messages.append(frame.decode("utf-8", errors="replace"))
    return messages

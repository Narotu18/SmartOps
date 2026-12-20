from app.collector.parsers import (
    CRITICAL_SERVICE_NAMES,
    MetricRecord,
    ParseError,
    parse_output,
)
from app.collector.registry import Command


def _line_excluded(line: str, folded_keywords: tuple[str, ...]) -> bool:
    folded = line.casefold()
    return any(keyword in folded for keyword in folded_keywords)


def filter_lines(text: str, keywords: tuple[str, ...]) -> str:
    if not keywords:
        return text
    folded = tuple(item.casefold() for item in keywords)
    lines = text.splitlines(keepends=True)
    return "".join(
        line for line in lines if not _line_excluded(line.rstrip("\r\n"), folded)
    )


def _filter_records(
    records: list[MetricRecord], keywords: tuple[str, ...]
) -> list[MetricRecord]:
    if not keywords:
        return records
    folded = tuple(item.casefold() for item in keywords)
    result: list[MetricRecord] = []
    for model, fields in records:
        if model == "CustomOutput" and isinstance(fields.get("raw_text"), str):
            updated = dict(fields)
            updated["raw_text"] = filter_lines(fields["raw_text"], keywords)[:100000]
            result.append((model, updated))
            continue
        if any(
            isinstance(value, str) and _line_excluded(value, folded)
            for value in fields.values()
        ):
            continue
        result.append((model, fields))
    return result


def parse_command(command: Command, output: str) -> list[MetricRecord]:
    if command.parser == "raw":
        return [
            (
                "CustomOutput",
                {
                    "item_key": command.key,
                    "item_label": command.label or command.key,
                    "command_text": command.text[:512],
                    "parser_key": "raw",
                    "raw_text": filter_lines(output, command.exclude_keywords)[:100000],
                },
            )
        ]
    if command.parser:
        if command.parser in {"dmesg", "log_events"} and not output.strip():
            return []
        return _filter_records(
            parse_output(command.parser, output), command.exclude_keywords
        )
    if command.key == "systemctl":
        records: list[MetricRecord] = []
        for line in output.splitlines():
            parts = line.strip().split(None, 4)
            if not parts:
                continue
            if len(parts) < 4 or not parts[0].endswith(".service"):
                raise ParseError("不支持的systemctl列表格式")
            if len(parts[0]) > 128:
                raise ParseError("服务名超出字段长度")
            fields: dict[str, object] = {
                "service_name": parts[0],
                "active_state": parts[2],
                "sub_state": parts[3],
                "display_name": parts[4][:255] if len(parts) > 4 else None,
            }
            if parts[0] in CRITICAL_SERVICE_NAMES:
                fields["is_critical"] = True
            records.append(("ServiceStatus", fields))
        return _filter_records(records, command.exclude_keywords)
    key = "ethtool" if command.key.startswith("ethtool:") else command.key
    if key == "dmesg" and not output.strip():
        return []
    return _filter_records(
        parse_output(key, output), command.exclude_keywords
    )

"""Inspect Groove SPR sections locally without guessing atlas UVs or timing."""

import argparse
import json
from pathlib import Path
import struct


def inspect(data):
    if len(data) < 0x118:
        raise ValueError("SPR header is truncated")
    header = struct.unpack_from("<14I", data)
    sections = []
    for index in range(14):
        start, declared_end = struct.unpack_from("<QQ", data, 0x38 + index * 16)
        # The last section can have an unreliable endpoint (also noted by pita).
        end = min(declared_end, len(data)) if index == 13 else declared_end
        if not 0x110 <= start <= end <= len(data):
            raise ValueError(f"SPR section {index} has an invalid byte range")
        sections.append({"index": index, "start": start, "end": end,
                         "clamped": end != declared_end})
    for first, second in zip(sections, sections[1:]):
        if first["end"] > second["start"]:
            raise ValueError("SPR sections overlap or are out of order")

    names = {}
    for index in (6, 7, 9, 10, 11, 12, 13):
        section = sections[index]
        items = data[section["start"]:section["end"]].rstrip(b"\0").split(b"\0")
        if all(item and all(32 <= byte < 127 for byte in item) for item in items):
            names[str(index)] = [item.decode("ascii") for item in items]

    records = {}
    for section_index, count_index, stride, fmt in (
        (0, 1, 16, "<4i"), (1, 3, 8, "<2I"), (3, 7, 112, "<28i")
    ):
        section = sections[section_index]
        count = header[count_index]
        if count * stride == section["end"] - section["start"]:
            records[str(section_index)] = {
                "count": count, "stride": stride,
                "first_record": list(struct.unpack_from(fmt, data, section["start"])) if count else None,
            }
    return {"byte_length": len(data), "header": header, "sections": sections,
            "printable_string_tables": names, "fixed_record_candidates": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sprite", type=Path)
    args = parser.parse_args()
    with args.sprite.open("rb") as source:
        data = source.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        parser.error("SPR exceeds 16 MiB")
    try:
        print(json.dumps(inspect(data), ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

"""Inspect Groove SPR sections locally without guessing atlas UVs or timing."""

import argparse
import json
import math
from pathlib import Path
import struct


def inspect(data, *, all_records=False):
    if len(data) < 0x110:
        raise ValueError("SPR header is truncated")
    header = struct.unpack_from("<14I", data)
    sections = []
    compact = struct.unpack_from("<Q", data, 0x38)[0] == 0x110
    directory_end = 0x110 if compact else 0x118
    if len(data) < directory_end:
        raise ValueError("SPR directory is truncated")
    for index in range(14):
        offset = 0x38 + index * 16
        start = struct.unpack_from("<Q", data, offset)[0]
        implicit_end = compact and index == 13
        end = len(data) if implicit_end else struct.unpack_from("<Q", data, offset + 8)[0]
        if not directory_end <= start <= end <= len(data):
            raise ValueError(f"SPR section {index} has an invalid byte range")
        sections.append({"index": index, "start": start, "end": end,
                         "end_inferred_from_eof": implicit_end})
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
            if all_records:
                records[str(section_index)]["records"] = [
                    list(record) for record in struct.iter_unpack(
                        fmt, data[section["start"]:section["end"]])
                ]
    links = inspect_sprite_references(data, header, sections, records, all_records)
    return {"byte_length": len(data), "header": header, "sections": sections,
            "printable_string_tables": names, "fixed_record_candidates": records,
            "sprite_references": links}


def inspect_sprite_references(data, header, sections, records, all_records):
    if "0" not in records:
        return None
    start = sections[0]["end"]
    count = header[2]
    end = start + count * 60
    padding = sections[1]["start"] - end
    if not 0 <= padding < 16 or any(data[end:sections[1]["start"]]):
        return None
    sprite_count = records["0"]["count"]
    uses = [0] * sprite_count
    references = []
    for index in range(count):
        offset = start + index * 60
        sprite_index, *values = struct.unpack_from("<i5f", data, offset)
        if not 0 <= sprite_index < sprite_count or not all(map(math.isfinite, values)):
            return None
        uses[sprite_index] += 1
        if all_records:
            references.append({"sprite_index": sprite_index, "transform_candidate": values})
    negative = [
        index for index in range(sprite_count)
        if struct.unpack_from("<i", data, sections[0]["start"] + index * 16)[0] < 0
    ]
    result = {"stride": 60, "record_count": count, "negative_x_count": len(negative),
              "referenced_negative_x_count": sum(uses[i] > 0 for i in negative)}
    if all_records:
        result.update(records=references, uses_by_sprite_index=uses)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sprite", type=Path)
    parser.add_argument("--all-records", action="store_true")
    parser.add_argument("--atlas", type=Path, help="Local RGBA atlas PNG for Vault JSON export")
    args = parser.parse_args()
    with args.sprite.open("rb") as source:
        data = source.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        parser.error("SPR exceeds 16 MiB")
    try:
        result = inspect(data, all_records=args.all_records or args.atlas is not None)
        if args.atlas is not None:
            from PIL import Image
            frames = []
            with Image.open(args.atlas) as image:
                if image.format != "PNG" or image.width > 4096 or image.height > 4096:
                    raise ValueError("Expected a local PNG atlas at most 4096 × 4096")
                alpha = image.convert("RGBA").getchannel("A")
                for index, (x, y, w, h) in enumerate(
                    result["fixed_record_candidates"].get("0", {}).get("records", [])
                ):
                    if min(x, y) < 0 or min(w, h) <= 0:
                        continue
                    if x + w > image.width or y + h > image.height:
                        raise ValueError(f"Rectangle {index} exceeds the atlas")
                    if alpha.crop((x, y, x + w, y + h)).getbbox():
                        frames.append({"filename": f"spr_{index:03d}",
                                       "frame": dict(x=x, y=y, w=w, h=h)})
            if not frames:
                raise ValueError("No nonempty SPR rectangles found in the atlas")
            result = {"frames": frames, "meta": {"image": args.atlas.name}}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

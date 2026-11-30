"""List observed signature windows overlapping possible Recorder hooks (offline)."""
import argparse
import json
from pathlib import Path
import re

# Additional named sites from the a190d14 source review in OROCHI_RECORDER_REVIEW.md.
SOURCE_SITES = {0x514D70, 0x4D9DC0, 0x4DAA70, 0x5153A0, 0x139140, 0x217960}


def compare(header, report):
    sites = report["modules"]["subsdk1"]["hook_sites_named"]
    inventory = {int(site, 16) for site in sites}
    rows = re.findall(r'\{"([^"]+)", (0x[\da-fA-F]+), 0x\w+, 0x\w+, (?:true|false)\}', header)
    if len(rows) != 93:
        raise ValueError("Expected 93 observation windows")
    matches = []
    for index, (name, raw) in enumerate(rows, 1):
        offset = int(raw, 16)
        # A signature compares the first two words. Test known hook starts
        # against both; an unknown hook span cannot be inferred from its start.
        for address in (offset, offset+4):
            if address in inventory or address in SOURCE_SITES:
                matches.append(dict(order=index, name=name, signature=hex(offset), site=hex(address),
                                    inventory=address in inventory, named_source=address in SOURCE_SITES))
    return matches


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    header = Path(__file__).resolve().parents[1]/"engine/src/sigs.hpp"
    print(json.dumps(compare(header.read_text(), json.loads(args.report.read_text(encoding="utf-8-sig"))), indent=2))

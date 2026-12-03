"""Generate the synthetic Phase 3C package with a fresh identity."""
import argparse
import json
from pathlib import Path
import zipfile

PACKAGE_ID = "org.groovebuilder.phase3c.4a7bccde-01ce-46ba-aa0d-4c0af9a1635f"


def generate(destination):
    manifest = {
        "format": "groove-package/1", "profile": "runtime", "id": PACKAGE_ID,
        "version": "1.0.0", "title": "Custom Remix C", "engine_min": "0.6.0",
        "engine_contract": 1, "adapter": "multi", "results": "custom",
        "timeline": {"format": "gtf", "path": "timeline.gtf"},
        "required_capabilities": ["timeline.gtf"],
    }
    timeline = """first RING
start 0
results exit
at 2
RING.hoop
at 5
RING.hoop 2 0
at 8
RING.hoop
at 11
RING.hoop 2 0
at 16
switch KAERU cut
at 18
KAERU.frog3
at 21
KAERU.frog3
at 24
KAERU.frog3
at 27
KAERU.frog3
at 32
switch RING cut
at 34
RING.hoop
at 37
RING.hoop 2 0
at 40
RING.hoop
at 43
RING.hoop 2 0
end 48
finish 52
"""
    with zipfile.ZipFile(destination, "x") as archive:
        for name, contents in (("manifest.json", json.dumps(manifest, sort_keys=True)+"\n"),
                               ("timeline.gtf", timeline)):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, contents)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    generate(parser.parse_args().destination)

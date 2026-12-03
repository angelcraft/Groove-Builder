"""Package an owned WAV and existing GTF for Groove Builder authoring."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from remix_music import inspect

D_ID = "org.groovebuilder.remixd.49725745-6a11-48ec-b177-9b9f1cbbd27e"


def generate(audio, timeline, destination, bpm=137, offset=0.070):
    manifest = dict(format="groove-package/1", profile="editor", id=D_ID,
                    version="0.1.0", title="Remix D — Honeybee", engine_min="0.6.0",
                    engine_contract=1, adapter="multi",
                    timeline={"format":"gtf","path":"timeline.gtf"},
                    required_capabilities=["timeline.gtf"], results="custom",
                    editor=dict(bpm=bpm, musicOffsetSec=offset,
                                musicFilename="audio/music.wav", prologue="type_19",
                                jingle=-1, bgm=139, sprites={}))
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp)/"candidate.groove"
        with zipfile.ZipFile(staged, "x", compression=zipfile.ZIP_DEFLATED) as out:
            for name, body in (
                ("manifest.json", (json.dumps(manifest,ensure_ascii=False,sort_keys=True)+"\n").encode()),
                ("timeline.gtf", timeline.read_bytes()), ("audio/music.wav", audio.read_bytes())):
                entry=zipfile.ZipInfo(name)
                entry.create_system=3
                entry.external_attr=0o100644 << 16
                entry.compress_type=zipfile.ZIP_DEFLATED
                out.writestr(entry,body)
        result=inspect(staged)
        with destination.open("xb") as target:
            target.write(staged.read_bytes())
        return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("wav",type=Path)
    p.add_argument("gtf",type=Path)
    p.add_argument("new_project",type=Path)
    p.add_argument("--bpm",type=float,default=137)
    p.add_argument("--offset",type=float,default=0.070)
    a=p.parse_args()
    result=generate(a.wav,a.gtf,a.new_project,a.bpm,a.offset)
    print(json.dumps(result,indent=2))

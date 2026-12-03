"""Inspect a Groove Builder editor package and map chart ticks to PCM samples.

This is host preparation for the native audio contract. It does not produce
a Switch runtime package.
"""
import argparse
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
import wave
import zipfile

from gtf import compile_gtf

MAX_AUDIO = 48 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024


def number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(field + " must be a finite number")
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as error:
        raise ValueError(field + " must be finite") from error


def audio_frame(tick, bpm, offset, rate):
    """Editor convention: source seconds = offset + beats * 60 / BPM."""
    frame = (offset + Fraction(tick, 480) * 60 / bpm) * rate
    # Round once at the absolute position, avoiding cumulative beat drift.
    return (frame.numerator * 2 + frame.denominator) // (2 * frame.denominator)


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON field")
        out[key] = value
    return out


def inspect(package):
    raw = package.read_bytes()
    if len(raw) > MAX_TOTAL:
        raise ValueError("package too large")
    members = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 256:
            raise ValueError("too many entries")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            key = entry.filename.casefold()
            mode = entry.external_attr >> 16
            if (path.is_absolute() or ":" in entry.filename or "\\" in entry.filename
                    or any(p in ("", ".", "..") for p in entry.filename.split("/"))
                    or key in members or entry.flag_bits & 1
                    or stat.S_ISLNK(mode) or entry.is_dir()):
                raise ValueError("unsafe package entry")
            if entry.file_size > MAX_AUDIO:
                raise ValueError("entry too large")
            total += entry.file_size
            if total > MAX_TOTAL:
                raise ValueError("decompressed package too large")
            members[key] = entry
        for path, cap in (("manifest.json", 16384), ("timeline.gtf", 61440)):
            if path not in members or members[path].file_size > cap:
                raise ValueError("missing or oversized " + path)
        manifest = json.loads(archive.read(members["manifest.json"]), object_pairs_hook=unique_object)
        if manifest.get("format") != "groove-package/1" or manifest.get("profile") != "editor":
            raise ValueError("Groove Builder editor package required")
        if manifest.get("timeline") != {"format":"gtf", "path":"timeline.gtf"}:
            raise ValueError("GTF editor timeline required")
        meta = manifest["editor"]
        bpm = number(meta["bpm"], "bpm")
        offset = number(meta["musicOffsetSec"], "musicOffsetSec")
        if not 20 <= bpm <= 400 or not -600 <= offset <= 600:
            raise ValueError("BPM or offset outside preparation limits")
        path = meta.get("musicFilename")
        if not isinstance(path, str) or not path.startswith("audio/") or path.casefold() not in members:
            raise ValueError("referenced audio member missing")
        if members[path.casefold()].filename != path:
            raise ValueError("audio path casing mismatch")
        audio = archive.read(members[path.casefold()])
        timeline = compile_gtf(archive.read(members["timeline.gtf"]).decode("utf-8"))
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            channels, width, rate, frames = wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()
            if (wav.getcomptype() != "NONE" or channels not in (1, 2)
                    or width != 2 or rate not in (44100, 48000) or frames > rate*600):
                raise ValueError("preparation supports PCM16 mono/stereo at 44100/48000 Hz, up to 600 s")
            if len(wav.readframes(frames)) != frames*channels*width:
                raise ValueError("truncated PCM")
    except (wave.Error, EOFError) as error:
        raise ValueError("PCM WAV required for this preparation step") from error
    schedule = []
    for event in timeline.events:
        frame = audio_frame(event.tick, bpm, offset, rate)
        schedule.append(dict(tick=event.tick, operation=event.op, game=event.game,
                             source_frame=frame,
                             before_audio=frame < 0, after_audio=frame >= frames))
    return dict(format="groove-music-preparation/1", package_id=manifest["id"],
                audio_sha256=hashlib.sha256(audio).hexdigest(),
                bpm=str(bpm), offset_seconds=str(offset), sample_rate=rate,
                channels=channels, frames=frames, schedule=schedule,
                beat_zero_source_frame=audio_frame(0,bpm,offset,rate),
                native_audio_binding="unresolved", switch_playback_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editor_package", type=Path)
    parser.add_argument("new_report", type=Path)
    args = parser.parse_args()
    result = inspect(args.editor_package)
    with args.new_report.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")

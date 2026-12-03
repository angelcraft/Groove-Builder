"""Prepare private CWV audio from an editor .groove; never installs resources.

CWV encoding/decoding is delegated to the independently pinned MIT cwvtool.
The output remains a host candidate, not a supported engine runtime package.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import wave
import zipfile

from remix_music import inspect

CWVTOOL_REVISION = 'bbc0460c0f6a53d335d0211baae9d03bcd8c627f'


def read_cwv(data):
    if len(data) < 4096 or len(data) % 4096:
        raise ValueError('CWV size must be a positive multiple of 4096')
    footer = data[-256:]
    flags, rate, frames, mode, loop, length = struct.unpack_from('<6I', footer)
    if flags not in (2, 3) or rate not in (44100, 48000) or mode != 2 or not frames:
        raise ValueError('unsupported DPCM CWV header')
    channels = 1 + (flags & 1)
    if frames > rate * 600 or frames * channels > len(data) - 256:
        raise ValueError('CWV sample count exceeds data')
    if loop > frames or length > frames - loop:
        raise ValueError('CWV loop outside samples')
    return dict(sample_rate=rate, channels=channels, frames=frames,
                codec='CWV-DPCM', loop_start=loop, loop_length=length)


def read_wmb(data):
    """Expose raw evidence only: do not infer musical units or forge a WMB."""
    if len(data) < 36 or len(data) > 1024 * 1024 or len(data) % 4:
        raise ValueError('unsupported WMB size')
    words = struct.unpack('<' + 'I' * (len(data) // 4), data)
    if words[1] not in (44100, 48000):
        raise ValueError('unsupported WMB rate field')
    # Exact arithmetic of retail main+0x516910 for entry index zero,
    # conditional on payload pointing to byte zero of this resource.
    a, n, b = words[5:8]
    if b <= a or not n:
        raise ValueError('nonpositive first interval')
    return dict(bytes=len(data), rate_word=words[1],
                words=[dict(offset=hex(i*4), value=w) for i,w in enumerate(words)],
                native_516910_index0=(n * words[1] * 256) // (60 * (b-a)),
                payload_base_identity_verified=False, musical_units_verified=False)


def pcm_bytes(data):
    with wave.open(io.BytesIO(data), 'rb') as wav:
        if wav.getcomptype() != 'NONE' or wav.getsampwidth() != 2:
            raise ValueError('PCM16 required')
        shape = (wav.getframerate(), wav.getnchannels(), wav.getnframes())
        pcm = wav.readframes(shape[2])
    if len(pcm) != shape[1]*shape[2]*2:
        raise ValueError('truncated WAV')
    return shape, pcm


def prepare(package, converter, destination):
    report = inspect(package)  # Reuse the existing ZIP/path/size/CRC validator.
    if destination.exists():
        raise FileExistsError('destination already exists; overwrite forbidden')
    converter = converter.resolve(strict=True)
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        original = archive.read(manifest['editor']['musicFilename'])
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        source, encoded, decoded = [scratch / x for x in ('source.wav','honeybee.cwv','preview.wav')]
        source.write_bytes(original)
        for args in (['encode',str(source),str(encoded),'--name=GROOVE_REMIX_D'],
                     ['decode',str(encoded),str(decoded)]):
            subprocess.run([str(converter),*args],check=True,capture_output=True,timeout=120)
        cwv, preview = encoded.read_bytes(), decoded.read_bytes()
        metadata = read_cwv(cwv)
        shape, pcm = pcm_bytes(original)
        restored_shape, restored = pcm_bytes(preview)
        if shape != restored_shape or shape != (metadata['sample_rate'],metadata['channels'],metadata['frames']):
            raise ValueError('converter changed sample rate, channels or duration')
        # DPCM is lossy; do not claim a bit-exact round trip.
        original_samples = memoryview(pcm).cast('h')
        decoded_samples = memoryview(restored).cast('h')
        square_error = sum((a-b)**2 for a,b in zip(original_samples,decoded_samples))
        report.update(format='groove-native-music-assets/1', cwv=metadata,
                      converter_revision_required=CWVTOOL_REVISION,
                      converter_sha256=hashlib.sha256(converter.read_bytes()).hexdigest(),
                      cwv_sha256=hashlib.sha256(cwv).hexdigest(),
                      preview_sha256=hashlib.sha256(preview).hexdigest(),
                      sample_rmse=(square_error/len(original_samples))**0.5,
                      lossy=True, original_audio_modified=False,
                      wmb_generation='blocked: native payload contract unresolved',
                      install_allowed=False)
        # The complete private bundle appears together; never overwrite a prior run.
        destination.mkdir()
        try:
            (destination/'honeybee.cwv').write_bytes(cwv)
            (destination/'preview-decoded.wav').write_bytes(preview)
            (destination/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
        except BaseException:
            for path in destination.iterdir():
                path.unlink()
            destination.rmdir()
            raise
    return report


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('editor_package',type=Path)
    p.add_argument('cwvtool',type=Path)
    p.add_argument('new_private_directory',type=Path)
    a=p.parse_args()
    r=prepare(a.editor_package,a.cwvtool,a.new_private_directory)
    print(json.dumps({k:r[k] for k in ('cwv','cwv_sha256','sample_rmse','install_allowed')},indent=2))

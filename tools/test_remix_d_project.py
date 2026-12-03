import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import wave
import zipfile
from make_remix_d_project import generate

class ProjectRoundtrip(unittest.TestCase):
    def test_audio_identity_metadata_determinism_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            d=Path(root)
            wav=d/'own.wav'
            with wave.open(str(wav),'wb') as out:
                out.setnchannels(2);out.setsampwidth(2);out.setframerate(48000)
                out.writeframes(bytes(48000*4))
            gtf=d/'chart.gtf'
            gtf.write_text('first RING\nstart 0\nresults exit\nat 2\nRING.hoop\nend 4\nfinish 6\n')
            a,b=d/'a.groove',d/'b.groove'
            result=generate(wav,gtf,a)
            generate(wav,gtf,b)
            self.assertEqual(a.read_bytes(),b.read_bytes())
            self.assertEqual(result['audio_sha256'],hashlib.sha256(wav.read_bytes()).hexdigest())
            self.assertEqual(result['beat_zero_source_frame'],3360)
            with zipfile.ZipFile(a) as z:
                self.assertEqual(z.read('audio/music.wav'),wav.read_bytes())
                self.assertEqual(z.read('timeline.gtf'),gtf.read_bytes())
            with self.assertRaises(FileExistsError):generate(wav,gtf,a)

if __name__=='__main__':
    unittest.main()

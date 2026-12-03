import io
import json
from pathlib import Path
import tempfile
import unittest
import wave
import zipfile
from fractions import Fraction
from remix_music import inspect, audio_frame


class MusicPreparation(unittest.TestCase):
    def package(self, root, offset=0, bpm=120, broken=False):
        manifest={"format":"groove-package/1","profile":"editor","id":"org.test.remixd",
                  "timeline":{"format":"gtf","path":"timeline.gtf"},
                  "editor":{"bpm":bpm,"musicOffsetSec":offset,"musicFilename":"audio/own.wav"}}
        pcm=io.BytesIO()
        with wave.open(pcm,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000)
            w.writeframes(bytes(48000*2))
        path=Path(root)/"project.groove"
        with zipfile.ZipFile(path,"w") as z:
            z.writestr("manifest.json",json.dumps(manifest))
            z.writestr("timeline.gtf","first RING\nstart 0\nresults exit\nRING.hoop\nend 4\nfinish 6\n")
            z.writestr("audio/own.wav",pcm.getvalue()[:-10] if broken else pcm.getvalue())
        return path

    def test_import_editor_package_and_offset(self):
        with tempfile.TemporaryDirectory() as d:
            result=inspect(self.package(d,offset=0.25))
            self.assertEqual(result["beat_zero_source_frame"],12000)
            self.assertEqual(result["schedule"][0]["source_frame"],12000)
            self.assertEqual(result["native_audio_binding"],"unresolved")

    def test_fractional_bpm_has_no_incremental_drift(self):
        for tick in (0,1,480,10000000):
            sample=audio_frame(tick,Fraction(12345,100),Fraction(-1,4),48000)
            exact=(Fraction(tick,480)*60/Fraction(12345,100)-Fraction(1,4))*48000
            self.assertLessEqual(abs(sample-exact),Fraction(1,2))
        self.assertEqual(audio_frame(0,Fraction(120),Fraction(-1,4),48000),-12000)

    def test_invalid_audio_and_nonfinite_metadata(self):
        for opts in (dict(broken=True),dict(bpm=True),dict(offset=float("nan")),dict(bpm=0)):
            with self.subTest(opts=opts),tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError):
                    inspect(self.package(d,**opts))

if __name__=="__main__":
    unittest.main()

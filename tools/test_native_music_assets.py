import os
from pathlib import Path
import struct
import tempfile
import unittest
from native_music_assets import read_cwv, read_wmb, prepare
import test_remix_music


class NativeMusicAssets(unittest.TestCase):
    def cwv(self):
        b=bytearray(4096)
        struct.pack_into('<6I',b,len(b)-256,3,48000,20,2,0,0)
        return b

    def test_cwv_bounds(self):
        self.assertEqual(read_cwv(self.cwv())['channels'],2)
        for offset,value in ((0,1),(4,1),(8,10000000),(12,0),(16,19),(20,21)):
            b=self.cwv();struct.pack_into('<I',b,len(b)-256+offset,value)
            if offset==16:struct.pack_into('<I',b,len(b)-256+20,2)
            with self.subTest(offset=offset),self.assertRaises(ValueError):read_cwv(b)
        with self.assertRaises(ValueError):read_cwv(bytes(4095))

    def test_wmb_arithmetic_not_bpm(self):
        b=struct.pack('<11I',0,48000,0,1,0,0,1920,96000,7680,480000,0)
        r=read_wmb(b)
        self.assertEqual(r['native_516910_index0'],4096)
        self.assertFalse(r['musical_units_verified'])
        for bad in (b[:20],b+b'0',bytes(len(b))):
            with self.assertRaises(ValueError):read_wmb(bad)

    @unittest.skipUnless(os.environ.get('CWVTOOL'),'external MIT cwvtool not configured')
    def test_real_converter_package_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            package=test_remix_music.MusicPreparation().package(d,offset=0.07,bpm=137)
            dest=Path(d)/'native'
            report=prepare(package,Path(os.environ['CWVTOOL']),dest)
            self.assertFalse(report['install_allowed'])
            self.assertEqual(report['beat_zero_source_frame'],3360)
            self.assertEqual(report['sample_rmse'],0)
            self.assertTrue((dest/'preview-decoded.wav').is_file())
            with self.assertRaises(FileExistsError):prepare(package,Path(os.environ['CWVTOOL']),dest)

if __name__=='__main__':unittest.main()

"""Capture framing tests only; not physical audio acceptance."""
import importlib.util
from pathlib import Path
import struct
import unittest

path=Path(__file__).resolve().parents[1]/'audio_debug_server.py'
spec=importlib.util.spec_from_file_location('audio_debug_server',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class AudioCaptureTests(unittest.TestCase):
    def test_sequence_capture_preserves_every_pcm_byte(self):
        pcm=struct.pack('<hhh',-32768,0,32767)
        data=struct.pack('!4I',0x41495641,59,16000,3)+pcm
        self.assertEqual(module.decode_datagram(data),(pcm,59,16000))

    def test_legacy_debugger_still_returns_unchanged_pcm(self):
        pcm=struct.pack('<hh',42,-42)
        self.assertEqual(module.decode_datagram(pcm),(pcm,None,None))

    def test_truncated_or_inconsistent_capture_is_not_accepted(self):
        for data in (b'AIVA',struct.pack('!4I',0x41495641,1,16000,99)+b'\0\0',
                     struct.pack('!4I',0x41495641,1,24000,1)+b'\0\0',b'\0'):
            with self.subTest(data=data),self.assertRaises(ValueError):module.decode_datagram(data)

if __name__=='__main__':unittest.main()

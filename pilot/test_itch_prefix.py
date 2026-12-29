import gzip
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest
import zlib

from inspect_itch_prefix import (BODY_LENGTHS, MAX_COMPRESSED, MAX_INFLATED, diagnostic_tick,
                                 inspect_prefix, inspect_range)


def frame(kind, length, timestamp, suffix=b""):
    body = kind + bytes(4) + timestamp.to_bytes(6, "big") + suffix
    return length.to_bytes(2, "big") + body.ljust(length, b"\0")


START = frame(b"S", 12, 4, b"O")
DIRECTORY = frame(b"R", 39, 3)
ADD = frame(b"A", 36, 10)


class ItchPrefixTests(unittest.TestCase):
    def test_frames_inflate_and_count(self):
        result = inspect_prefix(gzip.compress(START + DIRECTORY + ADD))
        self.assertEqual(result["frame_counts"], {"S": 1, "R": 1, "A": 1})
        self.assertEqual(result["first_timestamp_ns"], 4)
        self.assertEqual(result["last_timestamp_ns"], 10)
        self.assertEqual(result["timestamp_inversions"], 1)
        self.assertEqual(result["displayed_delta_frames"], 1)
        self.assertTrue(result["gzip_member_eof"])

    def test_f14_keep_raw_order(self):
        high, ticks = None, []
        for timestamp in (4, 3, 6):
            high, tied = diagnostic_tick(high, timestamp)
            ticks.append((high, tied))
        self.assertEqual(ticks, [(4,False), (4,True), (6,False)])
        result = inspect_prefix(gzip.compress(START + DIRECTORY + frame(b"A", 36, 6)))
        self.assertEqual(result["timestamp_inversions"], 1)
        self.assertEqual(result["raw_timestamp_ties"], 0)
        self.assertEqual(result["diagnostic_prefix_max"], dict(last_ns=6,ties=1,adjusted=1,max_shift_ns=1))
        result = inspect_prefix(gzip.compress(START + DIRECTORY + DIRECTORY))
        self.assertEqual(result["last_timestamp_ns"], 3)
        self.assertEqual(result["raw_timestamp_ties"], 1)
        self.assertEqual(result["diagnostic_prefix_max"], dict(last_ns=4,ties=2,adjusted=2,max_shift_ns=1))

    def test_range_cut_can_leave_partial_header_or_body(self):
        for cut in (1, 7):
            with self.subTest(cut=cut):
                compressor = zlib.compressobj(wbits=16 + zlib.MAX_WBITS)
                partial = compressor.compress(START + DIRECTORY[:cut]) + compressor.flush(zlib.Z_SYNC_FLUSH)
                result = inspect_prefix(partial)
                self.assertFalse(result["gzip_member_eof"])
                self.assertEqual(result["complete_frames"], 1)
                self.assertEqual(result["trailing_unparsed_bytes"], cut)

    def test_finished_gzip_cannot_end_mid_frame(self):
        with self.assertRaisesRegex(ValueError, "inside a frame"):
            inspect_prefix(gzip.compress(START + DIRECTORY[:7]))

    def test_reject_invalid_framing_and_header(self):
        cases = (
            (DIRECTORY, "S/O"),
            (START + frame(b"?", 12, 4), "unsupported message"),
            (START + frame(b"R", 38, 4), "unexpected length"),
            (START + b"\0\0", "invalid body length"),
            (START + frame(b"R", 39, 86_400_000_000_000), "outside session"),
        )
        for raw, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    inspect_prefix(gzip.compress(raw))

    def test_byte_caps(self):
        with self.assertRaisesRegex(ValueError, "compressed prefix"):
            inspect_prefix(bytes(MAX_COMPRESSED + 1))
        with self.assertRaisesRegex(ValueError, "inflated prefix"):
            inspect_prefix(gzip.compress(bytes(MAX_INFLATED + 1)))

    def test_bad_gzip_checksum(self):
        corrupted = bytearray(gzip.compress(START))
        corrupted[-8] ^= 1
        with self.assertRaises(zlib.error):
            inspect_prefix(corrupted)

    def test_all_layouts_and_partial_headers(self):
        layouts = dict(S=12,R=39,H=25,A=36,F=40,E=31,C=36,X=23,D=19,U=35,P=44,Q=40,B=19,
                       Y=20,L=26,V=35,W=12,K=28,J=35,h=21,N=20,O=48,I=50)
        self.assertEqual(BODY_LENGTHS,layouts)
        stream = START + b"".join(frame(k.encode(),v,10) for k,v in layouts.items())
        receipt = inspect_prefix(gzip.compress(stream))
        self.assertEqual(receipt["complete_frames"],24)
        self.assertEqual(receipt["displayed_delta_frames"],7)
        self.assertEqual(receipt["complete_frames_sha256"],hashlib.sha256(stream).hexdigest())
        for tail in (b"\0\x33",b"\0\x0b",b"\0\x0c?",b"\0\x13h",
                     frame(b"h",21,86_400_000_000_000)[:13]):
            pack = zlib.compressobj(wbits=16+zlib.MAX_WBITS)
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                inspect_prefix(pack.compress(START+tail)+pack.flush(zlib.Z_SYNC_FLUSH))
        for kind,length in layouts.items():
            row = frame(kind.encode(),length,5)
            for n in range(1,len(row)):
                pack = zlib.compressobj(wbits=16+zlib.MAX_WBITS)
                r = inspect_prefix(pack.compress(START+row[:n])+pack.flush(zlib.Z_SYNC_FLUSH))
                self.assertEqual(r["trailing_unparsed_bytes"],n)
                self.assertEqual(r["complete_frames_sha256"],hashlib.sha256(START).hexdigest())
                self.assertEqual(r["inflated_prefix_sha256"],hashlib.sha256(START+row[:n]).hexdigest())

    def test_range_binding_and_expansion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body, record = root/"prefix.gz", root/"record.json"
            blob = gzip.compress(START+ADD*300,compresslevel=0,mtime=0)
            def save(n, **changes):
                body.write_bytes(blob[:n])
                data = dict(schema=1,scope="synthetic",day="2025-12-08",file="S120825-v50.txt.gz",
                            provider="generated",source_id="day-1",authorization="synthetic",
                            status=206,content_length=n,content_range=f"bytes 0-{n-1}/{len(blob)}",
                            sha256=hashlib.sha256(blob[:n]).hexdigest())
                data.update(changes)
                record.write_text(json.dumps(data))
                return hashlib.sha256(record.read_bytes()).hexdigest()
            day = "2025-12-08"
            key = save(4096)
            first = inspect_range(body,record,key,day)
            self.assertFalse(first["full_archive_verified"])
            self.assertEqual(set(first["elapsed_ns"]),{"local_read","inspect"})
            self.assertTrue(all(type(v) is int and v>=0 for v in first["elapsed_ns"].values()))
            self.assertFalse(first["gzip_member_eof"])
            self.assertEqual(first["compressed_sha256"],first["first_sha256"])
            for args in (("0"*64,day),(key,"2025-12-09"),(key,"2025-12-16"),(key,day,0),
                         (key,day,4096.0),(key,day,MAX_COMPRESSED+1)):
                with self.assertRaises(ValueError):
                    inspect_range(body,record,*args)
            body.write_bytes(blob[:4095])
            with self.assertRaises(ValueError):
                inspect_range(body,record,key,day)
            body.write_bytes(blob[:4097])
            with self.assertRaises(ValueError):
                inspect_range(body,record,key,day)
            key = save(8192)
            for pin in (None,"0"*64):
                with self.assertRaisesRegex(ValueError,"original"):
                    inspect_range(body,record,key,day,8192,pin)
            second = inspect_range(body,record,key,day,8192,first["first_sha256"])
            self.assertGreater(second["complete_frames"],first["complete_frames"])
            for fields in (dict(status=200),dict(status=206.0),dict(content_range="bytes 1-4096/8000"),
                           dict(content_range="bytes 0-4095/4096"),dict(content_range="bytes 0-4095/*"),
                           dict(content_length=4096.0),dict(content_length=4095),dict(schema=True),
                           dict(file="S120925-v50.txt.gz"),dict(extra=True),dict(authorization="  "),
                           dict(sha256="a"*64)):
                key = save(4096,**fields)
                with self.subTest(fields=fields),self.assertRaises(ValueError):
                    inspect_range(body,record,key,day)
            record.write_bytes(b'{"schema":1,"schema":1}')
            with self.assertRaisesRegex(ValueError,"duplicate"):
                inspect_range(body,record,hashlib.sha256(record.read_bytes()).hexdigest(),day)
            original = blob
            blob = gzip.compress(START+ADD*300,compresslevel=0,mtime=1)
            key = save(8192)
            with self.assertRaisesRegex(ValueError,"original"):
                inspect_range(body,record,key,day,8192,first["first_sha256"])
            blob = original
            key = save(4096,status=200)
            with patch("inspect_itch_prefix.read_bounded",side_effect=[record.read_bytes(),AssertionError()]) as read:
                with self.assertRaises(ValueError):
                    inspect_range(body,record,key,day)
                self.assertEqual(read.call_count,1)

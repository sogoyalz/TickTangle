import gzip
import unittest
import zlib

from inspect_itch_prefix import MAX_COMPRESSED, MAX_INFLATED, inspect_prefix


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

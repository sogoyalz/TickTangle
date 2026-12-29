"""Write small synthetic wire and gzip inputs for the decoder fuzz smoke test."""

import gzip
import struct
import sys
from pathlib import Path


def frame(message_type, payload, locate=0):
    body = message_type + locate.to_bytes(2, "big") + bytes(8) + payload
    return len(body).to_bytes(2, "big") + body


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    stock = b"AAPL    "
    directory = frame(b"R", stock + bytes(20), 1)
    add = frame(b"A", bytes.fromhex("0123456789abcdef") + b"B" + bytes.fromhex("00000064")
                + stock + bytes.fromhex("00123456"), 1)
    session = frame(b"S", b"O") + directory + add + frame(b"S", b"C")
    compressed = gzip.compress(session, mtime=0)
    (output / "session.itch").write_bytes(session)
    listing = frame(b"O", stock + b"Y" + bytes(28), 1)
    (output / "ended.itch").write_bytes(session[:-14] + listing + session[-14:] + bytes(2))
    (output / "session.gz").write_bytes(compressed)
    (output / "truncated.gz").write_bytes(compressed[:-1])
    from_dir = Path(__file__).resolve().parents[1]/"integration"
    sys.path.insert(0,str(from_dir))
    from replay_fixture import fixture, frame as timed
    wire = fixture(with_competitor=True)
    # Insert after the last valid price change, before S/M and S/C.
    cut = len(wire)-2*len(frame(b"S",b"M"))
    records = {
        "auction": timed(b"Q",1,7,bytes(8)+stock+bytes(12)+b"O"),
        "cross_mismatch": timed(b"Q",1,7,bytes(8)+b"MSFT    "+bytes(12)+b"O"),
        "unknown_locate": timed(b"Q",9,7,bytes(8)+stock+bytes(12)+b"O"),
        "stock_padding": timed(b"h",1,7,b"AAPL   "+bytes(1)+b"QH"),
        "invalid_center": timed(b"h",1,7,stock+b"AH"),
        "invalid_action": timed(b"h",1,7,stock+b"X?"),
        "halt": timed(b"h",1,7,stock+b"QH"),
        "non_primary": timed(b"h",1,7,stock+b"BH"),
        "oversize_cancel": timed(b"X",1,7,struct.pack(">QI",1,11)),
        "inverted": timed(b"D",1,2,struct.pack(">Q",1)),
        "unknown_delete": timed(b"D",1,7,struct.pack(">Q",999)),
    }
    (output/"regular.itch").write_bytes(wire)
    for name, extra in records.items():
        (output/(name+".itch")).write_bytes(wire[:cut]+extra+wire[cut:])


if __name__ == "__main__":
    main()

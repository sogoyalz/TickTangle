"""Rehearse both pilot days with generated inputs. Does not read an existing inventory."""
import argparse
import gzip
import hashlib
import json
import os
import struct
from pathlib import Path

import development as pilot
import study_capacity


def archive(second=False):
    from traffic import OPEN_NS, WINDOWS, MINUTE, SPAN
    wire = bytearray()
    names = {1:b"AAPL    ",2:b"RIVAL   ",3:b"SPY     ",4:b"BETA    "}
    if second:
        names[5] = b"NEW     "

    def frame(kind,loc,t,payload):
        body = struct.pack(">cHH",kind,loc,0)+t.to_bytes(6,"big")+payload
        wire.extend(struct.pack(">H",len(body))+body)

    oid = 0
    def add(loc,t,price,side=b"B"):
        nonlocal oid
        oid += 1
        frame(b"A",loc,t,struct.pack(">QcI8sI",oid,side,10,names[loc],price))

    frame(b"S",0,0,b"O")
    for loc,name in names.items():
        frame(b"R",loc,1,name+bytes(20))
        frame(b"H",loc,1,name+b"T     ")
    frame(b"S",0,OPEN_NS,b"Q")
    for loc in names:
        add(loc,OPEN_NS+1,100)
        add(loc,OPEN_NS+1,500,b"S")
    for i,t in enumerate(WINDOWS.values()):
        price = 110+10*i
        # A rival is still queued at the left edge. A reset there would invent a rescue.
        for _ in range(3):
            add(2,t-1,90)
        add(1,t,price)
        add(1,t+400,price+1)
        add(4,t+500,90)
        # The second version expires intrinsically at equality for a 300 ns job.
        add(3,t+MINUTE,price)
        add(3,t+MINUTE+300,price+1)
        add(2,t+2*MINUTE,90)
        add(1,t+2*MINUTE,price+2)
        add(1,t+2*MINUTE,90)
        add(1,t+2*MINUTE+700,price+3)
        if second:
            add(5,t+3*MINUTE,90)
        # The right edge is exclusive. This successor still sets the previous deadline.
        add(2,t+SPAN-401,90)
        add(1,t+SPAN-400,price+4)
        add(1,t+SPAN,price+5)
    frame(b"S",0,16*60*MINUTE,b"M")
    frame(b"S",0,16*60*MINUTE+1,b"C")
    return bytes(wire)


def generate(base, exe, day, wire):
    base.mkdir(mode=0o700)
    path = base/("S120825-v50.txt.gz" if day==pilot.FIRST else "S120925-v50.txt.gz")
    path.write_bytes(gzip.compress(wire,mtime=0))
    source = dict(file=path.name,provider="generated",authorization="synthetic",source_id=day,
                  sha256=pilot.study.sha(path),stream_sha256=hashlib.sha256(wire).hexdigest())
    inventory = base/"inventory.json"
    inventory.write_text(json.dumps(dict(schema=1,scope="synthetic",sessions={day:source}),sort_keys=True))
    result = study_capacity.capacity(exe,inventory,day,base/"sample")
    if result["status"]!="measured":
        raise ValueError("synthetic sizing failed")
    return result["report_sha256"]


def exercise(exe,base):
    base.mkdir(mode=0o700)
    day1 = generate(base/"training",exe,pilot.FIRST,archive())
    freeze = pilot.run("freeze",base/"freeze",base/"training/sample",day1)
    pin = freeze["manifest_sha256"]
    pilot.linked(base/"freeze",pin,base/"training/sample",day1)
    day2 = generate(base/"comparison",exe,pilot.SECOND,archive(True))
    prior = base/"freeze",pin,base/"training/sample",day1
    outputs = []
    for name in ("first","repeat"):
        record = pilot.run("compare",base/name,base/"comparison/sample",day2,*prior)
        pilot.linked(base/name,record["manifest_sha256"],base/"comparison/sample",day2,*prior)
        outputs.append(record)
    if outputs[0]!=outputs[1]:
        raise ValueError("pilot regeneration differs")
    return day1,day2,pin,outputs[0]["manifest_sha256"]


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    for key,value in zip(("training","comparison","freeze","report"),exercise(args.executable,args.output)):
        print(key,value)

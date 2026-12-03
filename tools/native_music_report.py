"""Private retail-main analysis of the known native music entry points.

Only offsets, mnemonics and direct-call targets are emitted. No instruction
bytes, audio resources or private paths enter the report.
"""
import argparse
import hashlib
import json
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

PIN = "87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722"
ROOTS = {"initSm":0x138B10,"prepareSm":0x139070,"waitAudio":0x139250,
         "playBgm":0x139140,"startGameplay":0x138CE0,"latency":0x137990}


def analyze(path):
    raw=path.read_bytes()
    if len(raw)!=0x1400000 or hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError("verified retail flat main required")
    decoder=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    functions={}
    # Stay inside the first contiguous instruction body, as the existing
    # native harness does. Tail calls and indirects are explicit boundaries.
    for name,start in ROOTS.items():
        end=start
        while end+4<=min(start+0x2000,0xA66BF0) and raw[end:end+4]!=bytes(4):
            end+=4
        calls=[];indirect=[];stack=[];returns=[];tails=[]
        for ins in decoder.disasm(raw[start:end],start):
            if ins.mnemonic=="bl":
                calls.append({"site":hex(ins.address),"target":ins.op_str})
            if ins.mnemonic in ("blr","br"):
                indirect.append({"site":hex(ins.address),"register":ins.op_str})
            if "sp" in ins.op_str and ins.mnemonic in ("sub","add","stp","ldp","mov"):
                stack.append({"site":hex(ins.address),"instruction":ins.mnemonic,"operands":ins.op_str})
            if ins.mnemonic=="ret":
                returns.append(hex(ins.address))
            if ins.mnemonic=="b":
                tails.append({"site":hex(ins.address),"target":ins.op_str})
        functions[name]={"start":hex(start),"scanned_end":hex(end),"direct_calls":calls,
                         "indirect_boundaries":indirect,"stack_operations":stack,
                         "returns":returns,"branches":tails}
    return {"kind":"groove-native-music-roots/1","retail_verified":True,
            "functions":functions,"abi_or_file_loading_proven":False}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("main_img",type=Path)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    report=analyze(a.main_img)
    with a.new_report.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2)
        stream.write("\n")

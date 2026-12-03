"""Private retail-main analysis of the known native music entry points.

Only offsets, mnemonics and direct-call targets are emitted. No instruction
bytes, audio resources or private paths enter the report.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64_const import ARM64_OP_IMM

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


def function_graph(raw, start, instruction_limit=1024):
    """Walk reachable basic blocks; RET and tail B terminate a block."""
    decoder = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    decoder.detail = True
    pending = [start]
    visited = set()
    rows, calls, tails, indirect = [], [], [], []
    while pending and len(visited) < instruction_limit:
        pc = pending.pop()
        if pc in visited or pc % 4 or not 0 <= pc < min(len(raw), 0xA65000):
            continue
        visited.add(pc)
        ins = next(decoder.disasm(raw[pc:pc+4], pc, count=1), None)
        if ins is None or raw[pc:pc+4] == bytes(4):
            continue
        rows.append(dict(site=hex(pc), operation=ins.mnemonic, operands=ins.op_str))
        if ins.mnemonic == "ret":
            continue
        if ins.mnemonic in ("br", "blr"):
            indirect.append(dict(site=hex(pc), register=ins.op_str))
            if ins.mnemonic == "br":
                continue
        if ins.mnemonic in ("bl", "b"):
            target = ins.operands[0].imm
            (calls if ins.mnemonic == "bl" else tails).append(target)
            if ins.mnemonic == "b":
                continue  # Tail target gets its own node.
        elif (ins.mnemonic.startswith("b.") or ins.mnemonic in ("cbz", "cbnz", "tbz", "tbnz")):
            operand = ins.operands[-1]
            if operand.type == ARM64_OP_IMM:
                pending.append(operand.imm)
        pending.append(pc+4)
    return dict(start=hex(start), instructions=sorted(rows,key=lambda x:int(x["site"],16)),
                direct_targets=sorted(set(calls)), tail_targets=sorted(set(tails)),
                indirect_boundaries=indirect, instruction_limit_hit=bool(pending))


def analyze_chain(path):
    raw = path.read_bytes()
    if len(raw) != 0x1400000 or hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("verified retail flat main required")
    # These are observed targets in the first private report, not conjectural offsets.
    roots = dict(ROOTS, soundInitA=0x128510, soundInitB=0x128580,
                 streamReady=0x1309A0, streamWorker=0x1392C0,
                 startRequest=0x128E40, audioState=0x129160,
                 audioPrepare=0x130D20, audioStart=0x130DA0)
    pending = [(name, address, 0) for name,address in roots.items()]
    functions = {}
    while pending and len(functions) < 80:
        name, start, depth = pending.pop(0)
        if str(start) in functions:
            continue
        node = function_graph(raw, start)
        node["label"] = name
        node["depth"] = depth
        functions[str(start)] = node
        if depth < 4:
            pending.extend(("callee", target, depth+1)
                           for target in node["direct_targets"]+node["tail_targets"]
                           if 0 <= target < 0xA65000 and str(target) not in functions)
    return dict(kind="groove-native-music-chain/2", retail_verified=True,
                functions=list(functions.values()), function_limit_hit=bool(pending),
                note="Private static IR; indirect targets and object ownership remain unverified")


def analyze_bindings(path):
    """Resolve only the observed loader factory and clock/resource boundaries.

    This is a private offline report. Vtable values are reported as raw image
    offsets, never treated as live pointers or an installable ABI.
    """
    raw=path.read_bytes()
    if len(raw)!=0x1400000 or hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError("verified retail flat main required")
    # 4EBB60 constructs vptr D56090+10. Resolve entries from the actual image.
    slots=[]
    roots={"request_constructor_continuation":0x4E17F4,
           "music_factory_constructor":0x4EBB60,
           "music_prepare":0x130990,"audio_state":0x129160,
           "clock_bind":0x515780,"clock_rate":0x5158F0,
           "clock_init":0x516130,"mark_conversion":0x516910}
    for index in range(8):
        value=struct.unpack_from("<Q",raw,0xD560A0+index*8)[0]
        code=value%4==0 and 0<value<0xA65000
        slots.append(dict(slot=index,raw_image_value=hex(value),code_offset=code))
        if code:
            roots["factory_vslot_"+str(index)]=value
    pending=[(label,start,0) for label,start in roots.items()]
    nodes={}
    while pending and len(nodes)<48:
        label,start,depth=pending.pop(0)
        if start in nodes:continue
        node=function_graph(raw,start)
        node.update(label=label,depth=depth)
        nodes[start]=node
        if depth<2:
            pending.extend(("callee",target,depth+1)
                           for target in node["direct_targets"]+node["tail_targets"]
                           if 0<target<0xA65000 and target not in nodes)
    end=raw.find(b"\0",0xA803F0,0xA80470)
    fmt=None if end<0 else raw[0xA803F0:end].decode("ascii",errors="replace")
    return dict(kind="groove-native-music-bindings/1",retail_verified=True,
                resource_path_format=fmt,factory_vtable_slots=slots,
                functions=list(nodes.values()),function_limit_hit=bool(pending),
                live_pointer_or_abi_verified=False,
                note="Factory slots bounded to eight; these are not proven interface boundaries")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("main_img",type=Path)
    p.add_argument("new_report",type=Path)
    p.add_argument("--bindings", action="store_true", help="Resolve observed factory slots and clock boundaries only")
    p.add_argument("--chain", action="store_true", help="Follow reachable native music call targets")
    a=p.parse_args()
    if a.chain and a.bindings:
        p.error("choose --chain or --bindings")
    report=analyze_bindings(a.main_img) if a.bindings else analyze_chain(a.main_img) if a.chain else analyze(a.main_img)
    with a.new_report.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2)
        stream.write("\n")

#!/usr/bin/env python3
"""
tntsim2litematic.py - convert a TNTSim block-coding preset JSON into a
Litematica .litematic file containing the spawned TNT entities.

The block program is executed exactly like the TNTSim web editor's
blockStateToList()/runBlockProgram():
  * count * mult TNT per spawn block
  * fuse = evaluated fuse expression (clamped 1..100000, stored as short)
  * th = even ? i*2*pi/total : random * 2*pi
  * if not cancelX: vx = f32(0.02) * sin(th)
  * if not cancelZ: vz = f32(0.02) * cos(th)
  * all entities are placed at the same point (0.5, 0.0, 0.5)
  * entities are written in execution order (list order == creation order)

Usage:
  python3 tntsim2litematic.py <preset.json> [-o out.litematic] [--seed N]
                              [--author NAME] [--pos X,Y,Z]
"""
import argparse
import gzip
import json
import math
import os
import random
import struct
import sys
import time
import uuid as uuid_mod

# ---------------------------------------------------------------- NBT writer
TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class Tag:
    __slots__ = ("id", "value", "elem")

    def __init__(self, tid, value, elem=None):
        self.id = tid
        self.value = value
        self.elem = elem


def Byte(v): return Tag(TAG_BYTE, int(v) & 0xFF)
def Short(v): return Tag(TAG_SHORT, int(v) & 0xFFFF)
def Int(v): return Tag(TAG_INT, int(v) & 0xFFFFFFFF)
def Long(v): return Tag(TAG_LONG, int(v) & 0xFFFFFFFFFFFFFFFF)
def Float(v): return Tag(TAG_FLOAT, struct.unpack(">I", struct.pack(">f", float(v)))[0])
def Double(v): return Tag(TAG_DOUBLE, struct.unpack(">Q", struct.pack(">d", float(v)))[0])
def String(v): return Tag(TAG_STRING, str(v).encode("utf-8"))
def ByteArray(v): return Tag(TAG_BYTE_ARRAY, bytes(b & 0xFF for b in v))
def IntArray(v): return Tag(TAG_INT_ARRAY, [int(x) & 0xFFFFFFFF for x in v])
def LongArray(v): return Tag(TAG_LONG_ARRAY, [int(x) & 0xFFFFFFFFFFFFFFFF for x in v])
def List(elem_id, items): return Tag(TAG_LIST, list(items), elem_id)
def Compound(items): return Tag(TAG_COMPOUND, list(items))


def _enc_payload(tag, out):
    tid = tag.id
    if tid == TAG_BYTE:
        out += struct.pack(">B", tag.value)
    elif tid == TAG_SHORT:
        out += struct.pack(">H", tag.value)
    elif tid == TAG_INT:
        out += struct.pack(">I", tag.value)
    elif tid == TAG_LONG:
        out += struct.pack(">Q", tag.value)
    elif tid == TAG_FLOAT:
        out += struct.pack(">I", tag.value)
    elif tid == TAG_DOUBLE:
        out += struct.pack(">Q", tag.value)
    elif tid == TAG_BYTE_ARRAY:
        out += struct.pack(">i", len(tag.value)) + tag.value
    elif tid == TAG_STRING:
        out += struct.pack(">H", len(tag.value)) + tag.value
    elif tid == TAG_LIST:
        out += struct.pack(">Bi", tag.elem, len(tag.value))
        for item in tag.value:
            _enc_payload(item, out)
    elif tid == TAG_COMPOUND:
        for name, child in tag.value:
            out += struct.pack(">B", child.id)
            nb = name.encode("utf-8")
            out += struct.pack(">H", len(nb)) + nb
            _enc_payload(child, out)
        out += struct.pack(">B", TAG_END)
    elif tid == TAG_INT_ARRAY:
        out += struct.pack(">i", len(tag.value))
        out += struct.pack(">%dI" % len(tag.value), *tag.value)
    elif tid == TAG_LONG_ARRAY:
        out += struct.pack(">i", len(tag.value))
        out += struct.pack(">%dQ" % len(tag.value), *tag.value)
    else:
        raise ValueError("bad tag id %r" % tid)


def encode_nbt(root_name, root_tag):
    out = bytearray()
    out += struct.pack(">B", root_tag.id)
    nb = root_name.encode("utf-8")
    out += struct.pack(">H", len(nb)) + nb
    _enc_payload(root_tag, out)
    return bytes(out)


# ------------------------------------------------- TNTSim expression engine
def f32(x):
    return struct.unpack(">f", struct.pack(">f", float(x)))[0]


def js_round(x):
    # Math.round: nearest integer, ties toward +infinity
    return int(math.floor(float(x) + 0.5))


def clamp(v, a, b):
    return min(max(v, a), b)


def ident(s):
    c = "".join(ch for ch in str(s or "").strip() if ch.isalnum() or ch == "_")
    if not c:
        return "i"
    if not (c[0].isalpha() or c[0] == "_"):
        c = "v" + c
    return c[:16] or "i"


def clean_num(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return js_round(v) if math.isfinite(v) else 0
    s = "" if v is None else str(v).strip()
    if s == "":
        return 0
    try:
        if s.lstrip("+-").replace(".", "", 1).isdigit() and "." not in s:
            return int(s)
    except Exception:
        pass
    return s


_ALLOWED_CHARS = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_+-*/%()., \t")


def eval_expr(expr, scope):
    if isinstance(expr, bool):
        return int(expr)
    if isinstance(expr, (int, float)):
        return js_round(expr)
    src = "" if expr is None else str(expr).strip()
    if src == "":
        return 0
    if src.lstrip("+-").replace(".", "", 1).isdigit() and src.count(".") <= 1:
        return js_round(float(src))
    src = "".join(ch for ch in src if ch in _ALLOWED_CHARS)[:60].strip()
    if src == "":
        return 0
    # identifiers used must exist in scope
    import re
    ids = []
    for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*", src):
        if m.group(0) not in ids:
            ids.append(m.group(0))
    sc = scope or {}
    for name in ids:
        if name not in sc:
            raise ValueError("Unknown variable %r in expression %r" % (name, src))
    # substitute identifiers with values (only safe names remain)
    py = src
    for name in ids:
        py = re.sub(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name),
                    "(" + repr(int(sc[name])) + ")", py)
    if "__" in py:
        raise ValueError("Invalid expression: %r" % src)
    try:
        r = eval(py, {"__builtins__": {}}, {})
    except Exception as e:
        raise ValueError("Invalid expression %r: %s" % (src, e))
    if not isinstance(r, (int, float)) or not math.isfinite(r):
        raise ValueError("Expression did not give a number: %r" % src)
    return js_round(r)


def for_count(frm, to, step):
    if step == 0:
        return 0
    if step > 0:
        return 0 if frm > to else (to - frm) // step + 1
    return 0 if frm < to else (frm - to) // (-step) + 1


# ------------------------------------------------- program execution
def program_to_spawns(state, cfg, seed=None):
    """Execute the block program and return list of dicts (fuse, vx, vz)."""
    c = cfg or {}
    even = bool(c.get("even", False))
    rng = random.Random(seed) if seed is not None else random.Random()
    # make the RNG behave like Math.random() when no seed given
    if seed is None:
        rng = random.SystemRandom()

    tops = []
    if isinstance(state, dict):
        inner = state.get("blocks")
        if isinstance(inner, dict):
            if isinstance(inner.get("blocks"), list):
                tops = inner["blocks"]
            elif isinstance(inner.get("blocks"), dict):
                tops = inner["blocks"].get("blocks", [])
        elif isinstance(inner, list):
            tops = inner
        elif isinstance(state.get("blocks"), list):
            tops = state["blocks"]
    if not tops:
        raise ValueError("No blocks found in preset")

    out = []
    LIMIT = 2000000
    MAX_COUNT = 100000
    MAX_FUSE = 100000
    steps = 0
    stopped = False
    f02 = f32(0.02)

    def spawn(sc, scope):
        nonlocal stopped
        sc = sc or {}
        total = (clamp(eval_expr(sc.get("count", 0), scope), 0, MAX_COUNT) *
                 clamp(eval_expr(sc.get("mult", 1), scope), 0, MAX_COUNT))
        fuse_val = eval_expr(sc.get("fuse", 80), scope)
        if fuse_val == 0:
            fuse_val = 1
        fuse = clamp(fuse_val, 1, MAX_FUSE)
        cancel_x = bool(sc.get("cancelX", False))
        cancel_z = bool(sc.get("cancelZ", False))
        for i in range(total):
            if len(out) >= LIMIT:
                stopped = True
                break
            if even and total > 0:
                th = i * math.pi * 2.0 / total
            else:
                th = rng.random() * math.pi * 2.0
            vx = 0.0 if cancel_x else f02 * math.sin(th)
            vz = 0.0 if cancel_z else f02 * math.cos(th)
            out.append({"fuse": fuse, "vx": vx, "vz": vz})

    def run_stack(node, scope):
        nonlocal stopped, steps
        while node and not stopped:
            steps += 1
            if steps > 200000:
                stopped = True
                break
            ntype = node.get("type")
            if ntype == "tnt_spawn":
                spawn(node.get("extraState", {}), scope)
            elif ntype == "tnt_loop":
                times = clamp(js_round(float((node.get("fields") or {}).get("TIMES", 1) or 1)), 1, 1000)
                inner = ((node.get("inputs") or {}).get("DO") or {}).get("block")
                for _ in range(times):
                    if stopped:
                        break
                    run_stack(inner, scope)
            elif ntype == "tnt_for":
                f = node.get("fields") or {}
                name = ident(f.get("VAR", "i"))
                frm = eval_expr(f.get("FROM", 1), scope)
                to = eval_expr(f.get("TO", 10), scope)
                raw_step = "" if f.get("STEP") is None else str(f.get("STEP")).strip()
                step = 1 if raw_step == "" else eval_expr(raw_step, scope)
                inner = ((node.get("inputs") or {}).get("DO") or {}).get("block")
                if step != 0:
                    i = frm
                    it = 0
                    while not stopped and it < 1000000 and (i <= to if step > 0 else i >= to):
                        child = dict(scope)
                        child[name] = i
                        run_stack(inner, child)
                        i += step
                        it += 1
            node = ((node.get("next") or {}).get("block")) or None

    for top in tops:
        if stopped:
            break
        if top.get("type") != "tnt_start":
            continue
        run_stack(((top.get("inputs") or {}).get("DO") or {}).get("block"), {})

    return out


# ------------------------------------------------- litematic writer
def make_entity(pos, motion, fuse, entity_id, rnd_uuid):
    u = rnd_uuid()
    return Compound([
        ("OnGround", Byte(0)),
        ("Air", Short(300)),
        ("block_state", Compound([
            ("Name", String("minecraft:tnt")),
            ("Properties", Compound([("unstable", String("false"))])),
        ])),
        ("UUID", IntArray([u[0], u[1], u[2], u[3]])),
        ("Invulnerable", Byte(0)),
        ("TicksFrozen", Int(2)),
        ("Motion", List(TAG_DOUBLE, [Double(motion[0]), Double(motion[1]), Double(motion[2])])),
        ("Rotation", List(TAG_FLOAT, [Float(0.0), Float(0.0)])),
        ("Pos", List(TAG_DOUBLE, [Double(pos[0]), Double(pos[1]), Double(pos[2])])),
        ("Fire", Short(0)),
        ("PortalCooldown", Int(0)),
        ("fall_distance", Double(0.0)),
        ("fuse", Short(fuse)),
        ("id", String("minecraft:tnt")),
        ("entityId", Int(entity_id)),
    ])


def build_litematic(spawns, name="Unnamed", author="abctools123", pos=(0.5, 0.0, 0.5), nudge="pos"):
    now_ms = int(time.time() * 1000)
    seed = int.from_bytes(os.urandom(8), "big")
    counter = [0]

    def rnd_uuid():
        counter[0] += 1
        r = random.Random((seed ^ (counter[0] * 0x9E3779B97F4A7C15)) & ((1 << 64) - 1))
        raw = r.getrandbits(128)
        # use a proper v4 uuid
        u = uuid_mod.UUID(int=(raw & ~(0xF << 76)) | (0x4 << 76), version=4)
        b = u.bytes
        return [struct.unpack(">i", b[0:4])[0], struct.unpack(">i", b[4:8])[0],
                struct.unpack(">i", b[8:12])[0], struct.unpack(">i", b[12:16])[0]]

    entities = []
    base_id = 100000
    for idx, s in enumerate(spawns):
        fuse = min(int(s["fuse"]), 32767)  # stored as NBT short
        if nudge == "pos":
            # TNTSim's first tick: move by the 0.02 nudge once, then zero velocity
            epos = (pos[0] + s["vx"], pos[1], pos[2] + s["vz"])
            emotion = (0.0, 0.0, 0.0)
        else:
            epos = pos
            emotion = (s["vx"], 0.0, s["vz"])
        entities.append(make_entity(epos, emotion, fuse, base_id + idx, rnd_uuid))

    root = Compound([
        ("MinecraftDataVersion", Int(4671)),
        ("Version", Int(7)),
        ("SubVersion", Int(1)),
        ("Metadata", Compound([
            ("Name", String(name)),
            ("Author", String(author)),
            ("Description", String("")),
            ("RegionCount", Int(1)),
            ("TotalVolume", Int(1)),
            ("TotalBlocks", Int(0)),
            ("TimeCreated", Long(now_ms)),
            ("TimeModified", Long(now_ms)),
            ("EnclosingSize", Compound([("x", Int(1)), ("y", Int(1)), ("z", Int(1))])),
        ])),
        ("Regions", Compound([
            ("Unnamed", Compound([
                ("BlockStatePalette", List(TAG_COMPOUND, [
                    Compound([("Name", String("minecraft:air"))])
                ])),
                ("BlockStates", LongArray([0])),
                ("TileEntities", List(TAG_COMPOUND, [])),
                ("PendingBlockTicks", List(TAG_COMPOUND, [])),
                ("PendingFluidTicks", List(TAG_COMPOUND, [])),
                ("Entities", List(TAG_COMPOUND, entities)),
                ("Position", Compound([("x", Int(0)), ("y", Int(0)), ("z", Int(0))])),
                ("Size", Compound([("x", Int(1)), ("y", Int(1)), ("z", Int(1))])),
            ]))
        ])),
    ])
    raw = encode_nbt("", root)
    return gzip.compress(raw, compresslevel=9, mtime=0)


# ------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description="Convert a TNTSim block preset JSON to a .litematic of TNT entities")
    ap.add_argument("input", help="block preset .json / .tntblocks file")
    ap.add_argument("-o", "--output", help="output .litematic (default: <preset name>.litematic next to input)")
    ap.add_argument("--seed", type=int, default=None, help="random seed for the horizontal jitter (default: random)")
    ap.add_argument("--author", default="abctools123")
    ap.add_argument("--pos", default="0.5,0.0,0.5", help="entity Pos relative to region origin (default 0.5,0.0,0.5)")
    ap.add_argument("--nudge", choices=["pos", "motion"], default="pos",
                    help="'pos' (default): bake the 0.02 nudge as a one-time Pos offset with Motion=0 (matches TNTSim's first tick); "
                         "'motion': store it as entity Motion instead")
    args = ap.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)
    state = data.get("blocks") or {}
    cfg = data.get("cfg") or {}
    stem = os.path.splitext(os.path.basename(args.input))[0]
    base = "".join(ch if ch.isalnum() or ch in " ._-+()[]" else "_" for ch in stem).strip() or "preset"

    spawns = program_to_spawns(state, cfg, seed=args.seed)
    if not spawns:
        print("Program spawned 0 TNT (empty loop?)", file=sys.stderr)
        sys.exit(1)

    pos = tuple(float(x) for x in args.pos.split(","))
    blob = build_litematic(spawns, name=base, author=args.author, pos=pos, nudge=args.nudge)

    out = args.output
    if not out:
        out = os.path.join(os.path.dirname(os.path.abspath(args.input)), base + ".litematic")
    with open(out, "wb") as f:
        f.write(blob)

    fuses = {}
    moving = 0
    for s in spawns:
        fuses[s["fuse"]] = fuses.get(s["fuse"], 0) + 1
        if s["vx"] != 0.0 or s["vz"] != 0.0:
            moving += 1
    print("Wrote %s" % out)
    print("  entities: %d (%d with random X/Z nudge, %d stationary)" % (len(spawns), moving, len(spawns) - moving))
    top = sorted(fuses.items())[:8]
    print("  fuse values: %d distinct, range %d..%d" % (len(fuses), min(fuses), max(fuses)))
    print("  e.g. " + ", ".join("fuse %d x%d" % (k, v) for k, v in top))


if __name__ == "__main__":
    main()

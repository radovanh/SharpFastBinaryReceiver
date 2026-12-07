"""Run the PC-1350 / PC-1360 SXBIN receiver in PokeComWin's headless core with a serial stream (see harness/SxHarness.java).

Needs: node + sc61860-asm.js (SharpPocketLib), java + javac 17+, PokeComWin.jar and its ROM folder
(env SX_POKECOM_JAR / SX_POKECOM_ROMS, else SBC Studio's sbc_config.toml in a sibling checkout).
Part of SharpFastBinaryReceiver, MIT License.
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)
import sxlib  # noqa: E402

CLASSES = os.path.join(tempfile.gettempdir(), "sxbin_harness_classes")
SRC = os.path.join(HERE, "harness", "tk", "horiuchi", "pokecom", "SxHarness.java")
# where the tests put things (bare CPU: the RAM is flat): receiver at AD, programs from LO
LAYOUT = {"1360": dict(ad=0xE800, lo=0xE030), "1350": dict(ad=0x6800, lo=0x6030)}


class Unavailable(Exception):
    pass


def _sbc_config():
    root = os.path.dirname(os.path.dirname(KIT))
    p = os.path.join(root, "SBC-Studio", "sbc_config.toml")
    if os.path.isfile(p):
        import tomllib
        with open(p, "rb") as f:
            return tomllib.load(f).get("emulators", {}).get("pokecomwin", {})
    return {}


def find_jar():
    j = os.environ.get("SX_POKECOM_JAR")
    if j and os.path.isfile(j):
        return j
    exe = _sbc_config().get("exe", "")
    if exe:
        j = exe if exe.lower().endswith(".jar") else os.path.join(os.path.dirname(exe), "app", "PokeComWin.jar")
        if os.path.isfile(j):
            return j
    raise Unavailable("PokeComWin.jar not found (SX_POKECOM_JAR)")


def find_roms():
    for d in (os.environ.get("SX_POKECOM_ROMS"), _sbc_config().get("roms")):
        if d and os.path.isdir(d):
            return d
    raise Unavailable("PokeComWin ROM folder not found (SX_POKECOM_ROMS)")


def classpath():
    jar = find_jar()
    cls = os.path.join(CLASSES, "tk", "horiuchi", "pokecom", "SxHarness.class")
    if not os.path.isfile(cls) or os.path.getmtime(cls) < os.path.getmtime(SRC):
        os.makedirs(CLASSES, exist_ok=True)
        r = subprocess.run(["javac", "-nowarn", "-cp", jar, "-d", CLASSES, SRC], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("javac failed:\n" + r.stdout + r.stderr)
    return jar + os.pathsep + CLASSES


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def make_sxb(load, data, exec_addr=0xFFFF, crc=None, hdr_bad=None):
    hdr = bytes([load & 255, load >> 8, len(data) & 255, len(data) >> 8, exec_addr & 255, exec_addr >> 8])
    c = crc16(data) if crc is None else crc
    chk = (-sum(hdr)) & 255
    if hdr_bad:
        chk = (chk + 1) & 255
    return b"SX" + hdr + bytes([chk]) + data + bytes([c >> 8, c & 255])


_images = {}


def image(model):
    if model not in _images:
        _images[model] = sxlib.build(model)
    return _images[model]


def installed(model, ad=None, lo=None, limit=None):
    """The receiver relocated to ad, parameters set -> (bytes, offsets dict)."""
    img = image(model)
    L = LAYOUT[model]
    ad = L["ad"] if ad is None else ad
    lo = L["lo"] if lo is None else lo
    limit = ad if limit is None else limit
    code = bytearray(img["code"])
    for o in img["relocs"]:
        v = (code[o] << 8 | code[o + 1]) + ad
        code[o], code[o + 1] = v >> 8, v & 255
    p = img["sym"]["PARAMS"]
    code[p:p + 4] = bytes([limit & 255, limit >> 8, lo & 255, lo >> 8])
    return bytes(code), img["sym"]


def run(model, sxb, bit=60, lead=300, stop=1, pause=400, gap=0, cut=-1, brk_at=-1, lo=None, limit=None,
        ad=None, max_steps=3_000_000, dump=(), keep=False, pattern=False, stop_data=None):
    """-> dict(status, steps, cycles, res = result block dict, mem = {addr: bytes}, iram, raw)"""
    L = LAYOUT[model]
    ad = L["ad"] if ad is None else ad
    code, sym = installed(model, ad, lo, limit)
    d = tempfile.mkdtemp(prefix="sxrun_")
    cf, sf = os.path.join(d, "code.bin"), os.path.join(d, "in.sxb")
    with open(cf, "wb") as f:
        f.write(code)
    with open(sf, "wb") as f:
        f.write(sxb)
    res_at = ad + sym["RES"]
    dumps = [(res_at, 12), (ad + sym["SAVE"], 8)] + list(dump)
    cmd = ["java", "-cp", classpath(), "tk.horiuchi.pokecom.SxHarness", "--model", model, "--rom-dir", find_roms(),
           "--load", f"{cf}:{ad:04X}", "--call", f"{ad:04X}", "--serial", sf, "--bit", str(bit), "--lead", str(lead),
           "--stop", str(stop), "--gap", str(gap), "--max-steps", str(max_steps)]
    if stop_data is not None:
        cmd += ["--stop-data", str(stop_data)]
    if pause:
        cmd += ["--pause-after", f"9:{pause}"]
    if cut >= 0:
        cmd += ["--cut", str(cut)]
    if pattern:
        cmd.append("--iram-pattern")
    if brk_at >= 0:
        cmd += ["--brk-at", str(brk_at)]
    for a, n in dumps:
        cmd += ["--dump", f"{a:04X}:{n}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not keep:
        shutil.rmtree(d, ignore_errors=True)
    out = r.stdout
    info = {"raw": out, "stderr": r.stderr}
    first = out.splitlines()[0] if out else ""
    info["status"] = first.split()[0].split("=")[1] if first.startswith("status=") else "?"
    for tok in first.split():
        if tok.startswith("steps="):
            info["steps"] = int(tok[6:])
        if tok.startswith("cycles="):
            info["cycles"] = int(tok[7:])
    mem = {}
    for ln in out.splitlines():
        if ln.startswith("dump "):
            _, a, h = ln.split()
            mem[int(a, 16)] = bytes.fromhex(h)
        if ln.startswith("iram "):
            info["iram"] = bytes.fromhex(ln.split()[1])
        if ln.startswith("reg "):
            info["reg"] = ln
    info["mem"] = mem
    rb = mem.get(res_at, b"\0" * 12)
    info["res"] = dict(header=rb[:9], status=rb[9], missing=rb[10] | rb[11] << 8)
    info["ad"] = ad
    return info


def read_mem(info, addr, n):
    """Bytes at addr..addr+n from a run made with dump=[(addr, n)]."""
    return info["mem"][addr][:n]


# ---- the BASIC stub in the real ROM (typed at the prompt) -------------------------------------------------

BASIC = {   # PokeComWin's machines: where BASIC starts after a cold start, the BASIC-start pointer
    "1350": dict(start=0x2030, ptr=0x6F01, boot_key=None),      # 16 KB card model
    "1360": dict(start=0x8030, ptr=0xFFD7, boot_key="Y"),       # 32 KB card model
}
SHIFTED = {
    "1350": {"!": "Q", '"': "W", "#": "E", "$": "R", "%": "T", "&": "Y", "?": "U", "@": "P", "^": "MINUS", "\\": "MLT",
             "<": "K1", ">": "K2"},
    "1360": {"!": "Q", '"': "W", "#": "E", "$": "R", "%": "T", "&": "Y", "?": "U", "@": "P", "^": "MINUS", "\\": "MLT",
             "(": "DIV", ")": "SCLN", "<": "COMMA", ">": "CLN"},
}


def type_text(model, text):
    out = []
    for c in text:
        if c == "\n":
            out.append("{ENTER}")
        elif c in SHIFTED[model]:
            out.append("{SHIFT}{" + SHIFTED[model][c] + "}")
        else:
            out.append(c)
    return "".join(out)


def state_file(model):
    return os.path.join(tempfile.gettempdir(), f"sxbin_boot_{model}.state")


def run_rom(model, program_lines, sxb=None, new_start=None, bit=53.4, lead=300, pause=1000, run_steps=60_000_000,
            dump=(), timeout=1800, extra=(), preload=(), brk_at=-1):
    """Boot the ROM (cached), type POKE <ptr>,new_start : NEW, type the program lines and RUN it; the stub CALLs the
    receiver, which gets `sxb` as a serial stream (from its first Port B read). -> dict like run(), plus 'lcd' rows."""
    b = BASIC[model]
    code_at = b["start"]
    d = tempfile.mkdtemp(prefix="sxrom_")
    cmd = ["java", "-Xss8m", "-cp", classpath(), "tk.horiuchi.pokecom.SxHarness", "--model", model, "--rom-dir", find_roms(),
           "--max-steps", "1"]
    st = state_file(model)
    if os.path.isfile(st) and os.path.getmtime(st) >= os.path.getmtime(SRC):
        cmd += ["--load-state", st]
    else:
        cmd += ["--boot", "2000000", "--save-state", st]
        if b["boot_key"]:
            cmd += ["--boot-key", b["boot_key"]]
    if new_start is not None:
        cmd += ["--pre-type", type_text(model, f"POKE &{b['ptr']:04X},&{new_start & 255:02X},&{new_start >> 8:02X}\n{{MODE}}NEW\n{{MODE}}")]
    text = "{MODE}" + "".join(ln + "\n" for ln in program_lines) + "{MODE}RUN\n"
    for k, (data, at) in enumerate(preload):
        pf = os.path.join(d, f"pre{k}.bin")
        with open(pf, "wb") as f:
            f.write(data)
        cmd += ["--load", f"{pf}:{at:04X}"]
    if brk_at >= 0:
        cmd += ["--brk-at", str(brk_at)]
    cmd += ["--type", type_text(model, text), "--run-steps", str(run_steps), "--lcd"]
    if sxb is not None:
        sf = os.path.join(d, "in.sxb")
        with open(sf, "wb") as f:
            f.write(sxb)
        ad = code_at
        cmd += ["--serial", sf, "--bit", str(bit), "--lead", str(lead), "--pause-after", f"9:{pause}",
                "--serial-pc", f"{ad:04X}:{ad + 0x200:04X}"]
    for a, n in dump:
        cmd += ["--dump", f"{a:04X}:{n}"]
    cmd += list(extra)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    shutil.rmtree(d, ignore_errors=True)
    info = {"raw": r.stdout, "stderr": r.stderr, "rc": r.returncode}
    mem = {}
    lcd = []
    for ln in r.stdout.splitlines():
        if ln.startswith("dump "):
            _, a, h = ln.split()
            mem[int(a, 16)] = bytes.fromhex(h)
        if ln.startswith("lcd "):
            lcd.append(ln[4:])
    info["mem"], info["lcd"] = mem, lcd
    return info


def screen_text(model, lcd):
    """The 4 x 24 text of the LCD rows, decoded with SBC Studio's ROM-font reader when that checkout is next to this one."""
    root = os.path.dirname(os.path.dirname(KIT))
    sbc = os.path.join(root, "SBC-Studio")
    if not os.path.isdir(sbc):
        return None
    sys.path.insert(0, sbc)
    from sbc import harness_sc61860 as h
    res = h.Result("status=loaded steps=0 pc=0000 cycles=0\n" + "\n".join("lcd " + r for r in lcd) + "\n")
    return h.screen_text(res, "pc" + model)

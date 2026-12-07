"""Shared helpers of the PC-1350 / PC-1360 SXBIN kit: fill in the template, assemble it, find the relocation sites.

Used by make_sxbin.py (builds the stubs) and by tests/test_sxbin.py. Part of SharpFastBinaryReceiver, MIT License.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

MODELS = {
    # RD pin mask of Port B; SIO lines opened / closed as BINRX does on the real machine
    "1360": dict(mask="&20",
                 open=["        LIDP &3800", "        ORID &0E                        ; SIO lines on (as BINRX60)"],
                 close=["        LIDP &3800", "        ANID &F1                        ; SIO lines off"]),
    "1350": dict(mask="&08",
                 open=["        LIP  &5D", "        ORIM &07", "        OUTB                            ; SIO lines on (as BINRX50)"],
                 close=["        LIP  &5D", "        ANIM &F8", "        OUTB                            ; SIO lines off"]),
}


def find_assembler():
    """sc61860-asm.js of SharpPocketLib's knowledgebase (env SC61860_ASM, or the sibling checkout)."""
    env = os.environ.get("SC61860_ASM")
    cands = [env] if env else []
    root = os.path.dirname(os.path.dirname(HERE))          # .../GitHub
    cands.append(os.path.join(root, "SharpPocketLib", ".knowledgebase", "Sharp", "SC61860", "tools", "sc61860-asm.js"))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("sc61860-asm.js not found: set SC61860_ASM (SharpPocketLib/.knowledgebase/Sharp/SC61860/tools/)")


def source(model, org=0):
    """The assembly text of one model at one origin."""
    m = MODELS[model]
    text = open(os.path.join(HERE, "sxbin_template.asm"), encoding="utf-8").read()
    s = "".join(f"        LP   &{n:02X}\n        LDM\n        LP   &11\n        ADM\n" for n in range(0x22, 0x29))
    sub = {"{{ORG}}": f"&{org:04X}", "{{MASK}}": m["mask"], "{{OPEN}}": "\n".join(m["open"]),
           "{{CLOSE}}": "\n".join(m["close"]), "{{SUM}}": s.rstrip("\n")}
    for k, v in sub.items():
        text = text.replace(k, v)
    return text


def assemble(text, name):
    """-> (bytes, {SYMBOL: address}); raises SystemExit with the assembler's errors."""
    asm = find_assembler()
    d = tempfile.mkdtemp(prefix="sxbin_")
    src, out = os.path.join(d, name + ".asm"), os.path.join(d, name + ".bin")
    with open(src, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    r = subprocess.run(["node", asm, src, "-q", "--sym", "-o", out], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        lst = subprocess.run(["node", asm, src], capture_output=True, text=True, encoding="utf-8", errors="replace")
        errs = [ln for ln in lst.stdout.splitlines() if "ERROR" in ln]
        raise SystemExit("assembly failed:\n" + "\n".join(errs[:30]) + "\n" + r.stderr[-600:])
    syms = {m.group(1): int(m.group(2), 16)
            for m in re.finditer(r"^\s+([A-Z_][A-Z0-9_]*)\s+\$([0-9A-F]{4})\s*$", r.stdout, re.M)}
    return open(out, "rb").read(), syms


def build(model):
    """-> dict(code=bytes at origin 0, sym=offsets, relocs=[offset of the high byte of every absolute address])."""
    a, sym = assemble(source(model, 0), f"sxbin_{model}_0")
    b, _ = assemble(source(model, 0x1000), f"sxbin_{model}_1000")
    if len(a) != len(b):
        raise SystemExit("the two origins give different sizes")
    sites = []
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            if y - x != 0x10 or a[i + 1] != b[i + 1]:
                raise SystemExit(f"byte {i:04X}: not the high byte of an absolute address ({x:02X} / {y:02X})")
            sites.append(i)
    return dict(code=a, sym=sym, relocs=sites)


if __name__ == "__main__":
    for mdl in MODELS:
        r = build(mdl)
        print(mdl, len(r["code"]), "bytes; relocation sites:", [f"{o:04X}" for o in r["relocs"]])
        print({k: f"{v:04X}" for k, v in r["sym"].items() if k in ("PARAMS", "RES", "SAVE", "IMG_END", "RXB", "START2")})

#!/usr/bin/env python3
"""make_sxbin - build the PC-1350 / PC-1360 SXBIN kit from sxbin_template.asm.

    python make_sxbin.py            -> sxbin_1360.asm, sxbin_1350.asm (the template for each model, origin 0)
                                       sxrecvb_1360.bas, sxrecvb_1350.bas (BASIC stub with the receiver as DATA lines)

Needs node and sc61860-asm.js (SharpPocketLib/.knowledgebase/Sharp/SC61860/tools; env SC61860_ASM).
The receiver is assembled twice (origin 0 and &1000); the bytes that differ are the high bytes of its absolute
addresses, and the stub adds the real address to them after it has POKEd the image (a relocation table).
.bas files end their lines with CR and the file with 1Ah, as BINRX's do (TEXT > Sio, OPEN "...,A,L,&1A").
Part of SharpFastBinaryReceiver, MIT License.
"""
import os
import sys

import sxlib

HERE = os.path.dirname(os.path.abspath(__file__))

# what differs between the two machines in the stub
STUB = {
    "1360": dict(
        title="PC-1360",
        low='ZL=PEEK(&FFF7)*256+PEEK(&FFF6)+48',                     # RAM start (set at boot) + &30 = BASIC's first address
        low_lines=[],
        top='ZT=PEEK(&FFD8)*256+PEEK(&FFD7)',                        # start of BASIC = first byte above the machine-code area
        ptr="&FFD7"),
    "1350": dict(
        title="PC-1350",
        low='ZL=&6030',
        low_lines=['F=PEEK(&6F00):F=F-16*INT(F/16):IF F<8 THEN LET ZL=&4030',
                   'IF F<4 THEN LET ZL=&2030'],                         # flags byte &6F00: 08h no card, 04h 8 KB card, 02h 16 KB card
        top='ZT=PEEK(&6F02)*256+PEEK(&6F01)',
        ptr="&6F01"),
}


def stub_text(model, img):
    st = STUB[model]
    code, sym = img["code"], img["sym"]
    sz, sm, nr = len(code), sum(code), len(img["relocs"])
    pl, rs = sym["PARAMS"], sym["RES"]
    sig = sum(b"SXB1")
    ln = []

    def add(n, text):
        ln.append((n, text))

    add(10, f"REM SXRECVB {st['title']} 4800 baud, .SXB")
    add(20, "REM (c) 2026 R.Hrebicek MIT; BINRX bit loop (c) 1993 Y.Akagawa")
    add(30, "REM FIRST: POKE %s,lo,hi : NEW (room for the receiver + your program)" % st["ptr"])
    n = 40
    add(n, st["low"])
    n += 1
    for t in st["low_lines"]:
        add(n, t)
        n += 1
    add(n, st["top"])
    add(n + 1, f"AD=ZL:ZS={sz}:ZF=AD+ZS:CLS:WAIT 0")
    add(n + 2, 'IF ZT>ZF THEN 80')
    add(n + 3, 'PRINT "RESERVE MORE:":PRINT "POKE %s,lo,hi";:PRINT ":NEW":END' % st["ptr"])
    n += 4                                        # 48 / 49 -> next free line number below
    # the install part
    add(80, "IF PEEK(AD+2)+PEEK(AD+3)+PEEK(AD+4)+PEEK(AD+5)=%d THEN 140" % sig)
    add(90, 'PRINT "INSTALLING":S=0:RESTORE 1000')
    add(100, "FOR I=0 TO ZS-1:READ D:S=S+D:POKE AD+I,D:NEXT I")
    add(110, f'IF S<>{sm} THEN POKE AD+2,0:PRINT "DATA DAMAGED":PRINT S;"/{sm}":END')
    add(120, f"FOR I=1 TO {nr}:READ O:V=PEEK(AD+O)*256+PEEK(AD+O+1)+AD:H=INT(V/256)")
    add(130, "POKE AD+O,H,V-256*H:NEXT I")
    # parameters and the waiting screen
    add(140, f"H=INT(ZT/256):POKE AD+{pl},ZT-256*H,H")
    add(150, f"V=ZF:H=INT(V/256):POKE AD+{pl + 2},V-256*H,H")
    add(160, f"ZR=AD+{rs}:FOR I=0 TO 11:POKE ZR+I,0:NEXT I:POKE ZR+9,9")
    add(170, f'PRINT "SXRECVB {model} 4800 8N1"')
    add(180, 'V=ZF:GOSUB 900:PRINT "FREE ";Q$;"-";:V=ZT-1:GOSUB 900:PRINT Q$')
    add(190, 'PRINT "SEND .SXB, 20 MS PAUSE":PRINT "AFTER HEADER. BRK=STOP"')
    add(200, "CALL AD")
    # the result
    add(210, "CLS")
    add(220, "ZC=PEEK(ZR+9):ZA=PEEK(ZR+3)*256+PEEK(ZR+2):ZN=PEEK(ZR+5)*256+PEEK(ZR+4)")
    add(230, "ZE=PEEK(ZR+7)*256+PEEK(ZR+6):M=PEEK(ZR+11)*256+PEEK(ZR+10)")
    add(240, "IF ZC=0 THEN 300")
    add(250, 'IF ZC=2 THEN WAIT:PRINT "ERR2 CRC - SEND AGAIN":END')
    add(255, 'IF ZC=3 THEN WAIT:PRINT "ERR3 ADDRESS REFUSED":END')
    add(260, 'IF ZC=4 THEN WAIT:PRINT "ERR4 BAD HEADER":END')
    add(265, 'IF ZC=7 THEN PRINT "ERR7 STOPPED (BRK)":WAIT:PRINT M;" BYTES MISSING":END')
    add(270, 'WAIT:PRINT "ERR";ZC;" SXBIN DID NOT RUN":END')
    add(300, 'PRINT "OK ";ZN;" BYTES AT ";:V=ZA:GOSUB 900:PRINT Q$')
    add(310, 'IF ZE=65535 THEN WAIT:PRINT "DONE":END')
    add(320, 'V=ZE:GOSUB 900:PRINT "RUN ";Q$;"? (Y/N)"')
    add(330, 'K$=INKEY$:IF K$="" THEN 330')
    add(340, 'IF K$="Y" THEN CALL ZE')
    add(350, "END")
    # V -> Q$ (4 hex digits)
    add(900, 'Q$="":FOR J=3 TO 0 STEP -1:D=INT(V/16^J)-16*INT(V/16^(J+1))')
    add(910, 'Q$=Q$+CHR$(48+D+7*(D>9)):NEXT J:RETURN')
    # data
    row = 1000
    for i in range(0, sz, 8):
        add(row, "DATA " + ",".join(f"&{b:02X}" for b in code[i:i + 8]))
        row += 10
    rel = img["relocs"]
    for i in range(0, len(rel), 10):
        add(row, "DATA " + ",".join(str(o) for o in rel[i:i + 10]))
        row += 10
    ln.sort()
    nums = [n for n, _ in ln]
    assert len(nums) == len(set(nums)), "duplicate line numbers"
    return "\r".join(f"{n} {t}" for n, t in ln) + "\r\x1a"


def main():
    for model in sxlib.MODELS:
        img = sxlib.build(model)
        text = sxlib.source(model, 0)
        open(os.path.join(HERE, f"sxbin_{model}.asm"), "w", encoding="utf-8", newline="\n").write(text)
        bas = stub_text(model, img)
        for line in bas.split("\r"):
            if len(line.rstrip("\x1a")) > 79:
                print(f"warning: {model}: line longer than 79 characters: {line[:40]}...")
        open(os.path.join(HERE, f"sxrecvb_{model}.bas"), "wb").write(bas.encode("ascii"))
        print(f"{model}: image {len(img['code'])} bytes, {len(img['relocs'])} relocations, stub {len(bas)} bytes")


if __name__ == "__main__":
    main()

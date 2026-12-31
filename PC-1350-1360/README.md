# SXBIN for the Sharp PC-1360 and PC-1350 - fast binary transfer from a PC

Loads a machine-code program from a PC into a Sharp **PC-1360** or **PC-1350** over the 11-pin port as a
raw binary `.sxb` file (the same format as the PC-G8xx, PC-E220 and PC-1600 kits), at **4800 baud, 8N1**.
The receiver is a 512-byte SC61860 routine, installed and started by a BASIC stub (`sxrecvb_1360.bas`,
`sxrecvb_1350.bas`). It replaces the BINRS200 / BINRX60 route and uses the one common `.sxb` format.

**Status: the receiver works on a real PC-1360 (2026-12-31, 16 KB card, 12,937 bytes, installed with `samples/install_1360_card16.bas`). The big BASIC stubs and the PC-1350 are tested in the PokeComWin emulator only.**
The emulator's mapping of CPU cycles to serial bits is not real hardware; the bit loop is Y. Akagawa's BINRX
(1993) unchanged (about 53.4 cycles per bit at 4800 baud), which is known to work on the real machines, so
the timing should hold, but please report what you find.

## Files

| File | What it is |
|---|---|
| `sxrecvb_1360.bas`, `sxrecvb_1350.bas` | BASIC stub with the receiver as DATA lines (about 4.5 KB). `RUN` installs it the first time. Line ends CR, end of file 1Ah |
| `sxbin_template.asm` | Receiver source (one template for both models) |
| `sxbin_1360.asm`, `sxbin_1350.asm` | The template filled in for one model (generated) |
| `make_sxbin.py`, `sxlib.py` | Generate the above (needs node and `sc61860-asm.js` from SharpPocketLib's `.knowledgebase/Sharp/SC61860/tools`; set `SC61860_ASM` if it is not a sibling checkout) |
| `samples/hello_1360.sxb` | Test file: prints `HELLO POCKET PC`, load and start address `E230` (PC-1360 with the receiver at `E030`). Source and `.bin` beside it |
| `pc-settings/` | Tera Term settings (4800 8N1) |
| `tests/` | `python tests/test_sxbin.py` - needs the PokeComWin jar and ROMs (see `tests/sxrun.py`) |

The PC tools (`bin2sxb.py`, `sxsend.py`) are those in `../PC-G8xx`.

## What you need

- A PC-1360 or PC-1350 with the serial cable (inverting level converter, as for BINRX / `SAVE "COM:"`).
- A PC-1360 needs nothing more. A **PC-1350 needs a RAM card (8 KB or more)**: the stub is about 4.5 KB, more than the
  machine's own program memory leaves.
- On the PC: `python sxsend.py` (`pip install pyserial`) or Tera Term, and your program as a `.bin`.

## Steps

1. **Reserve machine-code memory.** PC-1360: `POKE &FFD7,lo,hi` then `NEW` in PRO mode (the stub shows the exact
   command and `RESERVE MORE:` if the reservation is too small). PC-1350: `POKE &6F01,lo,hi`, then `NEW`. The
   receiver sits at the **bottom** of the reserved area (at BASIC's first address, e.g. `E030`, 512 bytes), your program goes above it, up to the new BASIC start. The stub prints the free range
   (`FREE xxxx-yyyy`) on its waiting screen.
2. **Get the stub into BASIC** (load `sxrecvb_1360.bas` as text over the serial port, or type it) and `RUN`.
   The first run installs and relocates the receiver (takes a while; it shows `DATA DAMAGED` and the byte sum if a line
   was lost). Later runs find the installed copy by its `SXB1` signature and start at once.
3. **Make the file:** `python ../PC-G8xx/bin2sxb.py prog.bin E230 --exec E230` (load address in hex; `--exec` makes the
   receiver offer to run it). The lowest usable address is the start of `FREE` on the waiting screen (receiver start + `&200`, e.g. `E230`); your program must be assembled for the address you send it to.
4. **Send it** when the waiting screen is shown:
   `python ../PC-G8xx/sxsend.py COM5 prog.sxb --baud 4800 --pause 20`
   Binary, 4800 baud, 8 data bits, no parity, 1 stop bit, no flow control. **The 20 ms pause after the 9 header bytes**
   is a safety margin for the address check the receiver does there (in the emulator the inline receive loop also coped without it; `--pause 20`, as the stub's screen says). Interrupts do not exist on
   the SC61860, but the keys are not scanned while receiving; **BRK (ON)** stops.
5. **Result:** `OK n BYTES AT xxxx`, `DONE`, or, if the file has a start address, `RUN xxxx? (Y/N)`. Any other key ends.

| Message | Meaning |
|---|---|
| `ERR2 CRC - SEND AGAIN` | CRC wrong; the bytes are stored but damaged |
| `ERR3 ADDRESS REFUSED` | the file does not fit between the lowest address and the receiver (or runs past it). Nothing stored |
| `ERR4 BAD HEADER` | marker, header check byte or length wrong. Nothing stored |
| `ERR7 STOPPED (BRK)` | BRK pressed; `n BYTES MISSING` follows. (On the PC-1350 the ROM may show `BREAK IN 200` instead) |
| `ERR9` | the receiver never ran |

## The receiver

`CALL AD` (AD = the receiver; the stub pokes the limit and the lowest address first). All registers and the internal RAM
below `&30` that BASIC uses are saved and restored. The result block `RES` (12 bytes at `AD+&1EC` at its final address,
offsets in `sxbin_<model>.asm`): the 9 header bytes as received, then the status (`0` OK, `2` CRC, `3` address, `4` header,
`7` BRK, `9` never ran) and the number of bytes missing (2 bytes).

Port B software UART: line inverted (idle 0, start 1); RD pin PC-1360 `&20`, PC-1350 `&08`; the SIO lines are opened with
`LIDP &3800 / ORID &0E` (PC-1360) or `LIP &5D / ORIM &07 / OUTB` (PC-1350) and closed again on exit.

## .sxb format

`SX`, load address (lo, hi), length (lo, hi), start address (`FFFF` = none), header check byte (bytes 2-8 add to 0 mod
256), data, CRC-16/XMODEM of the data (high byte first).

## Permanent set-up for a PC-1360 with a 16 KB card

For programs too big to share the card with the 4 KB stub. The receiver stays at `C030`, a 3-line starter at `F960`; programs
load at `C230` and must end at or below `F95F`.

1. `POKE &FFD7,&30,&E4`, `NEW` in PRO mode, check `PEEK &FFD8` = 228. Load `samples/install_1360_card16.bas` as text
   (`OPEN "1200,N,8,1,A,L,&1A"`, `LOAD`), then `RUN`: `RECEIVER OK`.
2. `POKE &FFD7,&60,&F9`, `NEW` in PRO mode, check `PEEK &FFD8` = 249. Load `samples/starter_1360_card16.bas` the same way.
3. For every program: `RUN`, then send the `.sxb`. The screen stays blank; the CRC of 13 KB takes about 30 seconds after the
   last byte. The program then starts at `C230`; a number other than 0 is the receiver's status.

## Not tested on real hardware

- the PC-1350, and the PC-1360 BASIC stub (the emulator checks logic and the bit window 52.3-54.7 cycles; the real machines' clock is about 256 kHz);
- how long the stub's install takes on a real machine and the BASIC stub on a PC-1350 with a real RAM card;
- whether the 20 ms pause is needed at all on real hardware; the PC-1350 `BREAK IN 200` behaviour.

Copyright (c) 2026 Radovan Hrebicek. MIT License (see the repository LICENSE).

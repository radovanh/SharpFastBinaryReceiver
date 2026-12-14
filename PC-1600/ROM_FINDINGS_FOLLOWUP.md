# PC-1600 ROM findings to follow up for SXRECV1600 / SXBIN

Written 2026-12-09 after reading the annotated PC-1600 ROM disassembly (`tinue/PC-1600-ROM`, NEW ROM) that is now stored in
SharpPocketLib: `.knowledgebase/Sharp/PC-1600/rom/` (listings `rom/disasm/new/PC1600-P2-B6.asm` = COM IOCS, `PC1600-P1-B3.asm` =
receive interrupt and `COM:` file driver). Full analysis: `.knowledgebase/Sharp/PC-1600/10-rom-com-driver-and-data-transfer.md`
(sections named below refer to it). **Nothing here is tested on hardware or in the emulator yet**; every item says how to test it.
ROM addresses are NEW-ROM addresses; the OLD ROM has the same IOCS numbers but its COM driver is older (no IOCS 22H/23H).

## Status 2026-12-10

- 1: fixed in code (2026-12-09), Calc-U-1600 suite run 2026-12-10: 21/21 pass (cf_ok / cf_crc model the sticky ROM error; new plain* and stub_plain cases cover marker SX).
- 2: CONFIRMED on a real PC-1600K (ROM byte 2) 2026-12-10: without leading FFh both 11h lost, with FFh intact. Receiver now accepts marker SX (plain, no 7D unescape) as well as SE; bin2sxe.py --plain; stub regenerated (444 B). gfxdemo_1600_plain.sxb (all special bytes) also OK on hardware; plain .sxb is now recommended. Open: run_tests.py has no plain case yet.
- 3: NOT applied: fast ring reader changes the receiver and cannot be tested here; awaiting owner decision.
- 4: CONFIRMED on a real PC-1600K 2026-12-10: INIT 512 + SETCOM ...,X,N + Tera Term Xon/Xoff + Binary ticked + 0 delay loads the stub (Binary unticked = ERROR 157 at once). README Quick start changed.
- 3 step (a): 19200 with the IOCS reader tested 2026-12-10: OK only with a ring of 2048+ for the 3747-byte demo (1024 fails, lost byte -> timeout); reader sustains ~0.9-1.4 KB/s. Fast ring reader NOT built: owner decided 9600 is sufficient (2026-12-10); setup and limits for 19200 are recorded in the README.
- 5, 6: applied to README (Troubleshooting + Hardware probes).
- Backup of the previous README/this file: `backup_20261210/`.

Priority order: 1 is a probable real defect in `sxbin_1600.asm`, 2 explains/removes the escaping, 3 and 4 are speed and usability.

## 1. A receive error is sticky: `getc_raw` then returns the error flags as data (probable bug) - **FIXED 2026-12-09**

**Fix applied:** on CF `getc_raw` now calls IOCS 05H (read and clear the flags), sets `sx_serr` and polls again through the idle/timeout step (`sxbin_1600.asm`; image 415 -> 422 bytes, stub regenerated). SharpPocketLib `PC-1600/sxbin/shim.asm` now models the sticky ROM behaviour (CF + NZ + A = flags, no byte taken, until IOCS 05H), so `run_tests.py` cases `cf_ok` / `cf_crc` exercise it. **Not run:** the suite needs Calc-U-1600 on Windows; the fix was assembled only. Real-hardware effect unknown until tested.

Evidence (`COMRDBYTE`, ROM A040H, §4 step 3): `CRCV1` (IOCS 07H) tests the error byte `F150H` **before** it looks at the ring. If any
bit is set it returns **CY, NZ, A = F150H and consumes no byte**, and `CRCV1` never clears `F150H`. Only IOCS **05H** (read and clear),
`1CH` (CCLRRB), a `CWCOM`/`CWDEV` or a file open clear it.

`sxbin_1600.asm` `getc_raw` (lines ~279-300) does `jr NC, gc_nc` / `jr NZ, gc_got`: on CY it only sets `sx_serr` and, because the flags
are NZ, hands the **flag value (e.g. 04H overrun, 08H-40H line errors) to the caller as a data byte**. The next call returns the same
value again, so after the first line error / overrun the rest of the transfer is a stream of identical junk bytes until the idle
timeout, and the real bytes still sit in the ring. The README statement "a receive error that does not damage the data (CRC OK) is
ignored" can then only happen when the error flag appears *after* the last data byte.

What causes an error in practice (§4 step 1): the interrupt drops the byte and ORs the TC8576 status into `F150H` for a framing,
parity or hardware-overrun condition, and sets bit 2 (**ring full -> byte lost**) when the write pointer would reach the read
pointer. A 512-byte ring and a 9600 baud sender should not overrun, but a baud rate mismatch, a noisy adapter, or a break at cable
connect is enough for one framing error.

Proposed change (small):
- on CF: `ld c,05h / call 01D8h` (read and clear `F150H`), set `sx_serr` (keep the flags in `sx_serr` as a bit mask: bit 2 overrun means a
  byte **was lost**, so the CRC cannot be good), and **go back to polling** instead of returning the byte;
- then a lost byte is reported as ERR 6 with the flag value instead of a silent junk stream, and a harmless error (e.g. one framing
  error on an idle line before the marker) no longer poisons the transfer;
- also clear `F150H` once right after `CCLRRB` at start (that call already does it; keep it).

Test: add to `PC-1600/sxbin/run_tests.py` a shim case where `CRCV1` returns CY + NZ + A = 04H for N calls without consuming data
(that is what the real ROM does), then normal bytes; the present code fails it, the fixed code passes. On hardware: send the
file with the PC set to a wrong baud rate for the first byte, or unplug/replug the cable during the send.

## 2. The ROM has a "binary file" mode that switches all conversion off: send `FFh` first (and the 11h mystery)

Evidence (§4 step 4-5, `COMRDXFER` A10EH): when a `COM:` file is opened (`OPEN "COM1:" FOR INPUT`, which the stub does) the ROM sets
`F13FH` b6 "start of file". The **first byte read** decides: **`FFh` = binary file (`F13FH` b4): every following byte is delivered
unchanged** (no XON/XOFF dropping, no SO/SI, no kanji sequences); any other first byte = text file with the conversions. The
decision is made per open, not per `SETCOM`.

What the ROM says about the bytes SXRECV1600 escapes (`0Ah 0Dh 0Eh 0Fh 11h 13h 1Ah 7Dh`) for a **text** stream with `SETCOM ...,N,N`
(X-control and S off, format byte b6 = b7 = 0):
- `11h` / `13h`: stored by the interrupt (the COM1 path tests `F131H` b6), returned by `CRCV1` (`LA0A5`: dropped only when the
  channel's b6 is set);
- `0Eh` / `0Fh`: absorbed only on a **7-bit** line with S (`format AND 8Ch = 88h`); not with 8 bits;
- `0Ah`, `0Dh`: no conversion on the receive side at all; `1Ah`: only `CRCVA` reports Z (the file layer stops at it), `CRCV1`
  does not look at it.
So by the listing **none of these bytes should be swallowed** with the stub's settings, yet the 2026-11-09 hardware test lost both
`11h` bytes of `hello_1600`. Candidates to test (cheapest first), all with the stub/receiver as it is:
1. `PEEK &F131` right after the stub's `OPEN` and again after `SXBIN` has run: is bit 6 (40h) really clear? (An `INIT` or an `OPEN`
   that re-reads other parameters, or a `SETCOM` ordering problem, would explain everything.) Also `PEEK &F13F` (b4/b6) and `&F14E`.
2. After a transfer in which `11h` went missing, `PEEK &F150` and `&F151`: a line error at that frame would have dropped the byte in the
   interrupt (`COMRXERR` drops it) - and see item 1 of this file, an error also poisons the following reads.
3. The `Tera Term` / USB adapter side (an adapter or terminal set to software flow control also eats 11h/13h before the cable).
4. Send the same file with a leading `FFh` (see below) and compare.

Possible simplification **if (4) works on hardware**: let the sender prepend `FFh` (SXBIN already skips junk before the `SE`
marker, which the README says is tested) and drop the escaping, i.e. accept plain `.sxb` for the PC-1600 as well - no 7Dh
escape code, no expansion of the file, and one format for all PC-G8xx/E220/PC-1600 senders. The `FFh` must be the **very first byte
the ROM sees after the open**: the stub must not read from the channel before, and (per §5) bytes sent before `OPEN` are discarded
anyway. Keep the escaped `.sxe` as the fallback until it is proven on real hardware.

## 3. Faster: read the ring directly (bypassing IOCS) and use 19200 / 38400 baud

Evidence (§1, §2, §4):
- `SETCOM` accepts up to **38400 baud** (divisor = 76800 / baud; the baud word is 2 at 38400, 4 at 19200); the README says other baud
  rates are untested.
- Each `CRCV1` call is `RST 18H` -> bank 6 `COM_B6` -> function table -> `COMRDBYTE` -> `RINGNEXT` (masks all interrupts, updates
  pointers) -> `COMRDXFER`; roughly 700-900 T-states per byte (estimate, not measured) = ~250 us at 3.58 MHz = ~4000 bytes/s,
  about 40 kbit/s: 19200 baud (1920 B/s) is plausible with the IOCS path, **38400 baud (3840 B/s) is not** with the IOCS alone.
- The receive interrupt keeps filling the ring regardless (it runs even inside other interrupts, `08` §3), so a reader only has to
  keep up on average, not per byte.

Fast path: the ring is plain RAM in the always-mapped page `F000-FFFF` - start `F140H`, end `F142H`, read pointer `F144H`, write pointer
`F146H` (words), empty when `F144H == F146H`. A reader loop: compare the two words, load the byte at `(F144H)`, advance with wrap
(`end -> start`), store the new read pointer with **one** `ld (F144H),de` (one instruction, interrupt-safe because the ISR only reads
`F144H` for its full test). No bank switch, no mask changes, no conversions: also nothing that could eat 11h. Keep the `F150H` check
(item 1) once per polling pass. Things the IOCS path did that the fast path must keep consistent:
- **RTS deadlock risk**: the COM1 interrupt **drops RTS when exactly 8 bytes are free** (port 23H b5, unless manual mode `F14FH` b7; this
  happens even with X-control off, `COMRXPUT` 64F8H), and only the IOCS reader (`RINGNEXT` at 8 bytes left, or an empty ring: `RTSON`) raises it
  again. A fast-path reader that skips the IOCS must therefore either (a) run with a sender that ignores CTS (the current kit: Tera Term, flow
  control none) and a ring big enough for the whole burst, or (b) raise RTS itself (`in/out` port 23H with the `F14FH` image, as `RTSON` 9E93H does) when it
  has drained the ring - or switch RTS to manual control once (IOCS 10H, E b7 = 1; see `CWOUTS`) and keep it asserted;
- reading the pointers is only valid while the file is open (`F14E` b7) and the buffer is the one from `INIT`.
Risk: it relies on internal ROM variables that are the same in OLD and NEW ROM (the OLD listing uses the same `F140H-F146H` variables; its read routine has an odd special case for a write pointer of 0000H, see `rom/disasm/old` A0FEH) but are not a
documented interface; keep the IOCS path as a switch/fallback and say so in the README.

Test order: (a) 19200 with the present IOCS code; (b) fast path at 9600 (must give the same bytes); (c) fast path at 19200 and 38400.
Measure with the 2749-byte `gfxdemo_1600.sxe` (about 3 s at 9600).

## 4. Usability: load the BASIC stub without per-line delays

Today the stub load needs 50-100 ms per line in the terminal because `LOAD "COM1:"` tokenizes slower than 9600 baud (ERROR 142 at line
~190 with a 512-byte ring: the ring overran, `F150H` b2). The ROM has flow control built in:
- **XON/XOFF** (§4 step 2): with X-control **on** (`SETCOM "COM1:",9600,8,N,1,X,N`) the receiver sends XOFF (13h) when exactly 8 bytes are
  free and XON at 8 bytes left, and drops XON/XOFF from the data (fine for a BASIC listing: it has no 11h/13h). Set the terminal's flow
  control to **Xon/Xoff** and send `sxrecv1600_serial.bas` with 0 ms delay.
- or **RTS/CTS** (`OUTSTAT "COM1:"` = automatic RTS: dropped at 8 bytes free) with a cable that carries pin 4 -> adapter CTS; the upstream
  dumper procedure moved >50 KB this way with a 1024-byte buffer.
- `COMREAD` also holds the sender after each 256-byte record (IOCS 22H) and waits 8 delay units (23H), so hardware or XON/XOFF pacing is the
  intended mode for `LOAD "COM1:"`.
Test: `INIT "COM1:",512`, `SETCOM "COM1:",9600,8,N,1,X,N`, `LOAD "COM1:"`, Tera Term flow control Xon/Xoff, 0 ms/line. If it works, replace
the 50-100 ms/line instruction in `README.md` Quick start; keep the `N,N` setting for the **data** phase (the stub's own `SETCOM`).

## 5. Small facts for the README troubleshooting section

- Bytes sent **before** `OPEN "COM1:"` are discarded (`OPEN` runs `CWDEV` -> `CCLRRB`), and `INIT`/`SETCOM` alone do not start the receiver
  (`OPEN` runs `CSETHS`: RS and ER on). This explains "a freshly switched-on PC-1600 just waited forever" - already handled by the stub's `OPEN`.
- `CWCOM` (every `SETCOM`) also **empties the ring and clears `F150H`**: do not call `SETCOM` after the sender has started.
- `INIT "COM1:",n` reserves the ring as the work area of ROM module 0FH (`PTRTAB` entry 0FH); too little free memory returns an error; size 0
  falls back to the 40-byte internal ring at `F158H-F17FH`.
- IOCS **09H** gives the bytes waiting (DE) and **0AH** the free space: a cheap "is the ring about to overflow" meter for a debug line on the LCD.
- BREAK is polled through port 1BH b1 (the ON/BREAK latch), not read from the serial line.
- The ROM's own timeout counter (`F156H`, 0.5 s ticks, limits `F14CH`) is what `CRCVA` (IOCS 04H, the waiting variant) uses; the polls-based timeout
  of SXBIN could be replaced by IOCS 04H with `F14CH` set, but it would block inside the ROM, so BREAK handling would have to rely on the ROM's check.
- OLD ROM (`PEEK #(0,&7FFF)` = 130): no IOCS 22H/23H (only used by `LOAD`), RTS not raised again when the ring is read, COM2 flow control tests COM1's
  flag. SXBIN uses none of these.

## 6. Hardware probes worth one session with a PC-1600 and a cable

`PEEK &F131,&F134,&F13F,&F14E,&F14F,&F150,&F151,&F152` in BASIC at these moments: after the stub's `SETCOM`, after `OPEN`, while the waiting
screen is up, after a good transfer, after a failed one. Also `PRINT PEEK #(0,&7FFF)` (ROM version 4 / 5 / 130 - the machine type matters for every claim here).

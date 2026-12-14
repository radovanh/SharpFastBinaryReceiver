# SXRECV1600 - fast binary transfer from a PC to a Sharp PC-1600

Loads a machine-code program from a PC into a Sharp **PC-1600** over its RS-232C port (`COM1:`)
as binary, with the `.sxb` header/CRC of the PC-G8xx and PC-E220 kits. **Main method: a plain `.sxb` with one leading `FFh` byte** (`bin2sxe.py --plain`); the older escaped `.sxe` still works. A small BASIC
stub installs, starts and reports; a **444-byte machine-code receiver, SXBIN**, sits at
`C0C5` (the start of the machine-code area). It checks the header, the target address and a CRC-16.

Status: **tested on a real PC-1600** (stub load, install, `hello_1600.sxe` received and run: `PROG RAN`),
2026-11-09, plus 10 scripted runs in Calc-U-1600 (there the serial IOCS is replaced by a test shim, the
emulator's Windows build has no serial link). The 23-byte sample and the 2749-byte graphics demo have been run on hardware;
other baud rates and the timeout length are untested. Please report the screen text if something fails.

## How it differs from the G8xx receiver

SXBIN does not touch the UART. It reads the bytes through the ROM's serial IOCS (`CRCV1`, `CALL 01D8h`),
so the ROM interrupt handler fills the `COM1:` receive buffer (the stub sets 512 bytes with `INIT`) and
SXBIN only fetches them. Interrupts stay on, there is no bit timing and no stop-bit trick. The line
settings are those of BASIC `SETCOM`. The stub uses `SETCOM "COM1:",9600,8,N,1,N,N`:
**no XON/XOFF and no SI/SO**, which would eat bytes of binary data.

## Files

| File | What it is |
|---|---|
| `sxrecv1600_serial.bas` | The BASIC stub (receiver as DATA lines, 4 KB) plus the EOF byte `1Ah`: send it over the serial port to `LOAD "COM1:"` (or open it in the emulator). Rebuilt by `make_stub.py`. |
| `sxrecv1600_serial_nodata.bas` | Short stub (2 KB) for a PC-1600 where SXBIN is already installed: it only checks the receiver, sets the range and runs it (`SXBIN missing` otherwise). Built by `make_stub.py` together with the full stub. |
| `sxbin_1600.asm` | The receiver's source (z80asm / zasm dialect); `sxbin_1600.bin` / `.lst` are its build |
| `make_stub.py` | Rebuilds the stub from the `.bin` + `.lst` (`python make_stub.py sxbin_1600.bin sxbin_1600.lst`) |
| `bin2sxb.bat` | PC tool: `bin2sxb prog.bin C300 --exec C300` makes the plain `.sxb` with the leading `FFh` (the main format) |
| `bin2sxe.py`, `bin2sxe.bat` | PC tool: `.bin` to `.sxe` (escaped transfer file) |
| `samples\` | `hello_1600.sxe` (prints `PROG RAN`, load `C300`) and its source |
| `samples\gfxdemo_1600.sxe` | 3.7 KB graphics demo (needs `NEW "S0:",&1500`) built on the PC-1600 graphics library (load/start `C300`) |
| `pc-settings\` | Tera Term settings (9600 8N1, no flow control) |

Make `.sxb` files with **`bin2sxe.bat` / `bin2sxe.py --plain`** (Python 3). Do **not** send plain `.sxb` files from the G8xx kit as they are: without the leading `FFh` the PC-1600 serial layer eats some bytes (see below). `bin2sxe.py` without `--plain` makes the escaped `.sxe` fallback.

## Quick start (everything you type or set)

**Tera Term** (Setup > Serial port): 9600 baud, 8 data bits, parity none, 1 stop bit. Flow control **Xon/Xoff** while
sending the stub, **none** for the programs (or merge `pc-settings\TeraTerm_SXRECV1600_9600.INI`, flow control none).
Setup > General: `Transmit delay` 0 ms/char and 0 ms/line.

**PC-1600, once after a reset** (PRO mode for `NEW`; `MODE` key switches PRO/RUN):
```
NEW "S0:",&1000                      reserves C0C5-CFFF for machine code, ERASES the BASIC program
INIT "COM1:",512                     receive buffer (flow control keeps it from overrunning; 4096 also works)
SETCOM "COM1:",9600,8,N,1,X,N        9600 8N1, XON/XOFF ON for this load only (the stub sets N,N itself)
LOAD "COM1:"                         now it waits (BUSY) for the stub
```
**Tera Term**: File > Send file > `sxrecv1600_serial.bas`, **Binary ticked** (unticked gives ERROR 157 at once),
no delay. XON/XOFF tested on a real PC-1600K 2026-12-10. Without XON/XOFF: `SETCOM ...,N,N`, `INIT "COM1:",4096`,
flow control none, Binary unticked and 50-100 ms per line instead.
The file ends with the EOF byte `1Ah` that finishes `LOAD` (if it stays BUSY press Ctrl+Z in the terminal window).

**PC-1600**: `RUN`. The first run installs the receiver (a while), the screen shows the waiting text.
**Tera Term**: File > Send file > `prog.sxb` (make it with `bin2sxe.py prog.bin C300 --exec C300 --plain`; an escaped `prog.sxe` also works), **Binary ticked**, delay 0.
**PC-1600**: answer `Y` to `Run &C300 ?`.

After the stub is loaded you only need `RUN` and the second send for every further program. The stub sets
`SETCOM` and `INIT "COM1:",512` itself on each run, and **opens the channel** (`MAXFILES=1`, then `OPEN "COM1:" FOR INPUT AS #1`;
without MAXFILES the OPEN gives error 150 "too many files",
`CLOSE` afterwards). Without an open channel the ROM does not fill the receive buffer: a freshly switched-on
PC-1600 (where the stub was not loaded by `LOAD "COM1:"`) just waited forever. If an older stub does this,
type `LOAD "COM1:"`, press BREAK, and run it again, or reload the current `sxrecv1600.bas`.

## 1. Reserve the machine-code area (once after a reset)

`NEW "S0:",&1000` in PRO mode reserves `C0C5-CFFF` for machine code (n minus `&C5` bytes) and **erases the
BASIC program**, so do it before loading the stub. SXBIN uses `C0C5-C245`; your program may use
`C246-CFFF`. For a bigger area use a bigger number: **n is a size, not an address** (`NEW "S0:",&1200` gives
`C0C5-D1FF`; `&D1FF` is refused, the largest is about `&2EFF`). The stub reads the reserved size itself at
run time (the word at `F8BEh` = `C000h` + n) and shows the free range on the waiting screen, e.g. `C246-D1FF free`;
With a memory module (e.g. CE-161) in S0 the word points into the module (`NEW "S0:",&1200` gave `9200`, seen on a real
PC-1600): the reservation is then in the module, internal RAM is **not protected** by `NEW`, and the stub uses
`C246-DFFF` (variables grow down from `EFFF`).
nothing to edit. (`make_stub.py --top EFFF` makes a stub with a fixed top instead.)

## 2. Load the BASIC stub (once)

- **Real PC-1600**: the commands above. `LOAD "COM1:"` tokenizes each line, which is slower than 9600 baud:
  without XON/XOFF (or the big buffer and the per-line delay) it stops with **ERROR 142** (receive error / buffer full)
  part-way (seen at about line 190 with a 512-byte buffer, or at once with a too small `INIT`). Send **`sxrecv1600_serial.bas`**; without its
  EOF byte `1Ah` the `LOAD` stays BUSY. `LOAD` receives, `SAVE "COM1:",A` sends.
  (The PB-100 Data Communicator is reported not to work for this.)
- **Calc-U-1600**: File menu > load BASIC program, pick `sxrecv1600_serial.bas` (the plain variant without the trailing `1Ah` was removed 2026-12-10; not retried in the emulator).

`RUN`. The first run installs the receiver from the DATA lines; later runs find it already there
(signature and byte sum are checked every time) and start at once. The screen shows:

```
SXRECV1600 9600 8N1
C246-CFFF free
Send .SXB as binary
BREAK=stop
```

## 3. Send the program

`python bin2sxe.py prog.bin C300 --exec C300 --plain` makes `prog.sxb` (without `--plain`: the escaped `prog.sxe`, also accepted). While the waiting screen is up, send it as
**binary**, 9600 baud 8N1, no flow control, **no transmit delay** (`pc-settings\TeraTerm_SXRECV1600_9600.INI`).

## The .sxe file format (why escaped)

On a real PC-1600 the byte `11h` (XON) was swallowed by the serial layer even with XON/XOFF switched off in
`SETCOM` (seen with `hello_1600`: both `11h` bytes missing, then `ERR 8`). So the sender escapes every byte
that a serial layer or terminal might eat: `0Ah 0Dh 0Eh 0Fh 11h 13h 1Ah 7Dh` are sent as `7Dh`, then the byte
xor `20h`. Everything else is the `.sxb` layout of `..\PC-G8xx\README.md`: marker **`SE`** (not `SX`),
load address, length, start address, header check, data, CRC-16/XMODEM (high byte first). The header
check, length and CRC refer to the **unescaped** bytes. A plain `.sxb` is not recognised (nothing happens).

## 4. Result

```
OK 23 bytes at &C300
Run &C300 ? (Y/N)          (only when the file has a start address)
```
`Y` runs it with `CALL`; end the program with `RET`. Errors show `ERR<n>` and a text:

| n | Text | Meaning |
|---|---|---|
| 2 | `CRC - send again` | CRC wrong; the bytes are stored but damaged |
| 3 | `address refused` | outside `C246..T` (and, for a LARGE reservation, `80C5-BFFF`); nothing stored |
| 4 | `bad header` | header check failed or length 0 (nothing stored) |
| 6 | `serial error` | the ROM reported receive errors and the CRC is wrong: check baud/format/cable |
| 7 | `stopped (BRK)` | BREAK pressed |
| 8 | `timeout` | no byte for ~4 s in the data phase. Line 2: `n of m bytes` (data stopped), or `data ok, CRC missing` (data complete, the 2 CRC bytes did not come: a byte was lost earlier). Line 3 shows the first 8 bytes stored at the load address (compare with your program) |
| 9 | `SXBIN did not run` | |

A receive error that does not damage the data (CRC OK) is ignored: status 0.

## LARGE programs from SBC (SharpBasic Compiler `$MEMORY LARGE`): code in a memory module

A LARGE program has two parts: `<name>.lo.sxe` (code, loads at **80C5h-BFFFh**, the first bank of a RAM module
in slot 1) and `<name>.hi.sxe` (internal RAM, from `C246`). Send both, `lo` first, then `CALL #0,&80C5`.
Prepare once after a reset with the `NEW "S0:",&n` that the SBC build prints (for a 32 KB module `n` is at least
`&8000`, e.g. `&9000`), **before** loading the stub. The stub then shows both ranges:

```
SXRECV1600 9600 8N1
80C5-BFFF,C264-CFFF free
```
The stub allows `80C5-BFFF` as a second range only when a memory module is the first S0 run (ADTBL entry `01h`) **and**
`NEW` reached into internal RAM (the pointer at `F8BEh` is `C000h` or more, which is the case for the LARGE `NEW` of a 32 KB
module, `n` of `&8000` and more; a 16 KB module was not probed). With a small `NEW` or no module a block at `80C5` is refused (`ERR 3`).
Checked in Calc-U-1600 (CE-1600M in slot 1, serial IOCS shimmed): `NEW &8200` gives `C200`, `&9800` gives `D800`,
`&1000` gives `9000`; the whole of `80C5-BFFF` (including the last bytes) is stored and read back.
The pointer is `C000h + n - module size`: `n + 4000h` with a 32 KB module, `n + 8000h` with a 16 KB one (CE-161,
probed 2026-12-08), so with 16 KB `n` must be at least `&4001` (and `&4265` for the stub to start at all).
**Fixed 2026-12-08:** a plain `CALL` from BASIC to internal RAM leaves **bank 1** in page 2 when a 32 KB module is
in slot 1 (port 31h = 16h, also with `CALL #0,&addr`; Calc-U-1600, real ROM). The old receiver stored the
`80C5-BFFF` block into whatever page 2 held, i.e. bank 1, while a LARGE program runs from bank 0. SXBIN now maps
bank 0 itself for that range and puts page 2 back on exit (still 415 bytes). **Send the new stub once**: an older
SXBIN at `C0C5` is replaced automatically (byte sum). With the CE-1601M in slot 2 made a RAM disk (`NEW0`,
`INIT "S2:","F"`), slot 1 is the first S0 run again and the second range works the same way. **Real hardware:
not tried** (ADTBL on a real module, `BLOAD`-free `CALL #0,&80C5` after a receive).
Do not use ROM `PRTASTR` with a string inside bank 0 (it hung in the emulator); SBC programs do not.

## Larger sample: graphics demo

`samples\gfxdemo_1600.sxe` (3856 bytes to send, about 4 s) is a demo made with SharpPocketLib's
`PC-1600/graphics/plot_1600.asm`: nested boxes and a line fan, string art, concentric circles, a bouncing
ball, a marching block, a final disc. It loads at `C300` (start `C300`), so after the usual setup
(`NEW "S0:",&1500`, stub, `RUN`) send it and answer `Y` to `Run &C300 ?`. BREAK stops it; it returns to
BASIC by itself. Its 624-byte screen buffer lives at `D200-D46F`, inside the reserved area but not in the
file. Source: SharpPocketLib `PC-1600/sxbin/demo/gfxdemo_1600.asm` (the same `bin2sxe` command with
`C300` makes the `.sxe`). Confirmed on a real PC-1600.

## Using the receiver without the stub

Receiver at `C0C5`, entry `CALL &C0C5+16` (= `&C0D5`) after `POKE`ing the allowed range: word at
`&C0D8` = lowest address, word at `&C0DA` = highest (inclusive); default highest = 0 refuses everything.
Result block: `C0C5` status, `C0C7/8` bytes not received, `C0C9-C0CF` header (load, length, exec, check),
`C0D0` nonzero = a receive error was seen. A second allowed range: word at `&C0DC` = lowest, `&C0DE` =
highest (default 1 / 0 = off). Layout and details: header of `sxbin_1600.asm`.

## Troubleshooting

- `ERR SXBIN DATA damaged`: the stub was not loaded completely; load it again.
- Nothing arrives: if `SNDSTAT/RCVSTAT` handshaking is on and the cable has no CTS, try
  `RCVSTAT "COM1:",28` (checks off). Send only after the waiting screen shows (the 512-byte buffer
  overflows if you send before SXBIN fetches).
- The timeout is counted in polls (one ROM poll ~0.3 ms in the emulator, so ~4 s); not measured on real hardware.
- Error 8 after a good header, with `data ok, CRC missing` and stored bytes that lack some value (e.g. all
  `11h`): the file was sent without the leading `FFh` (use `--plain`) or is not an escaped `.sxe`, or the sender does not send Binary / adds delays.
- Keep every stub line short if you retype it (the emulator editor refused lines of about 80+ characters).
- Bytes sent **before** `OPEN "COM1:"` are discarded (the ROM's `OPEN` clears the ring); `INIT`/`SETCOM` alone do not
  start the receiver, `OPEN` does (the stub opens first). A freshly switched-on PC-1600 that "waits forever" was usually this.
- Do not call `SETCOM` after the sender has started: it also empties the ring and clears the error flags (`F150H`).
- `INIT "COM1:",n` reserves the ring from free memory (too little memory = error); size 0 falls back to a 40-byte internal ring.
- A receive error is sticky in the ROM: the stub now reads and clears it (IOCS 05H) and keeps polling; a lost byte
  (ring overrun, flag bit 2) is reported as `serial error` with a wrong CRC.
- Debug meter: IOCS 09H = bytes waiting in the ring (DE), 0AH = free space.
- BREAK is polled via port 1BH b1, not read from the serial line.
- Old ROM (`PRINT PEEK #(0,&7FFF)` = 130): no IOCS 22H/23H, RTS is not raised again when the ring is read. SXBIN uses none of these.
- Untested ideas (see `ROM_FINDINGS_FOLLOWUP.md`): a leading `FFh` makes the ROM treat a `COM:` file as binary (no conversions);
  19200 baud with the IOCS reader; XON/XOFF (`SETCOM "COM1:",9600,8,N,1,X,N`, terminal flow control Xon/Xoff) to send the
  stub without per-line delays.

### Plain `.sxb` with a leading `FFh` (works since 2026-12-10)

The ROM treats a `COM:` file as binary (no XON/XOFF, SO/SI or EOF conversion) when the **first byte after `OPEN` is `FFh`**.
`python bin2sxe.py prog.bin C300 --exec C300 --plain` makes `prog.sxb` = `FFh` + a normal `.sxb` (marker `SX`, no `7Dh`
escaping, no file expansion). The receiver accepts both markers: `SE` = escaped `.sxe`, `SX` = plain. Send the `.sxb`
as binary, delay 0. Tested on a real PC-1600K (`PRINT PEEK #(0,&7FFF)` = 2): `hello_1600` (contains `11h`) lost both
`11h` bytes without the `FFh` and arrived intact with it. `samples\gfxdemo_1600_plain.sxb` (has `0Ah 0Dh 0Eh 0Fh 11h 13h 1Ah 7Dh`) also works on the PC-1600K, so **plain `.sxb` is now the recommended format**; the `.sxe` remains as a fallback.

### 19200 baud (tested on a real PC-1600K, 2026-12-10)

Works when the receive ring can absorb the part of the file the receiver cannot keep up with. In the stub change line 20
to `INIT "COM1:",2048:SETCOM "COM1:",19200,8,N,1,N,N` and set the terminal to 19200 (no flow control, Binary, delay 0).
`gfxdemo_1600_plain.sxb` (3747 bytes): ring 4096 and 2048 OK, **1024 fails** (a byte is lost, the receiver then waits for it:
`ERR 8 timeout`, `&C0D0` = 1). So the receiver (ROM read + CRC) sustains roughly 900-1400 bytes/s (about 9-14 kbaud, estimated from
that one file): 9600 is always safe, at 19200 the ring must hold about 60% of the file or more. Not tested at 38400 or with
larger files; a direct ring reader (findings item 3) would be needed for those.

### Hardware probes (done in part)

In BASIC, `PEEK &F131, &F134, &F13F, &F14E, &F14F, &F150, &F151, &F152` after the stub's `SETCOM`, after `OPEN`, on the
waiting screen, after a good and after a failed transfer; also `PRINT PEEK #(0,&7FFF)` (ROM version 4 / 5 / 130). If `11h`
bytes still go missing: check `&F131` bit 6 (40h) is clear, `&F150`/`&F151` after the transfer, and the adapter's flow control.

## Tests

In SharpPocketLib: `PC-1600/sxbin/run_tests.py` (21 runs in Calc-U-1600, all passing 2026-12-10 with the 444-byte receiver, incl. plain `.sxb` with leading `FFh` and the stub end to end: good file with junk before
the marker, bad CRC, address below/above range, bad header, truncated, receive-error flag with good and
bad CRC, and the whole stub end to end). The serial IOCS is shimmed there.

Copyright (c) 2026 Radovan Hrebicek. MIT License (see `..\LICENSE`).

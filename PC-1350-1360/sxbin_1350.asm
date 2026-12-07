; ===========================================================================
; SXBIN for the Sharp PC-1350 / PC-1360 (SC61860) - fast binary receiver, .sxb format
;
; Part of SharpFastBinaryReceiver (MIT License, Radovan Hrebicek 2026).
; This is the TEMPLATE: make_sxbin.py fills in the {{...}} items for one model and
; writes sxbin_1360.asm / sxbin_1350.asm, assembles them at two origins to find the
; absolute addresses (relocation sites) and builds the BASIC stub.
;
; The serial bit loop (RXB) is the one of Y. Akagawa's BINRX (1993), which receives
; 4800 baud 8N1 on the real PC-1350 / PC-1360; its instruction sequence and WAIT
; constants are unchanged. What is new: the .sxb file format (header, address guard,
; CRC-16/XMODEM), one result block for the BASIC stub, and registers saved / restored.
;
; Flow: save registers -> open the SIO lines -> receive the 9-byte header into internal
; RAM -> check it (marker, header sum, length, address range) -> receive length+2 bytes
; straight to the load address (data + the 2 CRC bytes) -> CRC over the stored data ->
; close the lines, copy the result out, restore registers, RTN.
;
; Timing: bytes follow each other with ONE stop bit only inside the data (the code
; between two bytes is no longer than BINRX's). The header check needs time: the
; sender must leave a silent gap after the 9 header bytes (sxsend -Pause 20 ms) or
; use 2 stop bits.
;
; Internal RAM used (everything in &10-&2F is free for a CALLed routine, &30-&3F is not):
;   &10 R at entry   &11 temp   &12/13 end address E   &14/15 CRC (lo,hi)   &16/17 load copy
;   &18/19 N = length + 2   &1A phase (0 header, 1 data)   &1B temp2
;   &1C..&1F entry A, B, I, J
;   &20..&28 header (S X load len exec chk)   &29 status   &2A/2B bytes missing
;   &2C/2D limit (data must end at or below)   &2E/2F lowest allowed load address
; X, Y, K, L, M, N (registers 4..11) are parked in SAVE with one EXBD and swapped back.
;
; Status: 0 OK, 2 CRC, 3 address refused, 4 bad header, 7 BRK, 9 never ran.
; ===========================================================================

        ORG  &0000

START:  JRP  START2
        DB   "SXB1"                     ; signature (the stub checks it)

START2: LP   &1C
        EXAM                            ; entry A -> &1C
        LP   3
        LDM
        LP   &1D
        EXAM                            ; entry B -> &1D
        LP   0
        LDM
        LP   &1E
        EXAM                            ; entry I -> &1E
        LP   1
        LDM
        LP   &1F
        EXAM                            ; entry J -> &1F
        LIDP SAVE
        LP   4
        LIJ  7
        EXBD                            ; X,Y,K,L,M,N <-> SAVE (BASIC's values are parked)
        LDR
        LP   &10
        EXAM                            ; R at entry (the BRK path resets R to it)
        LIA  9
        LP   &29
        EXAM                            ; status 9 until the receiver has finished
        LIA  0
        LP   &2A
        LII  1
        FILM                            ; bytes missing = 0
        LIA  0
        LP   &1A
        LII  0
        FILM                            ; phase 0
        LIDP PARAMS
        LII  3
        LP   &2C
        MVWD                            ; limit, lowest address from the stub
        LIP  &5D
        ORIM &07
        OUTB                            ; SIO lines on (as BINRX50)
        LP   &20
        LIA  8
        PUSH
HDR:    CALL RXB
        EXAM                            ; (P) = byte
        INCP
        LOOP HDR                        ; 9 header bytes

; ---- check the header -----------------------------------------------------
        JRP  CHK
BADH:   LIA  4                          ; bad header
        JP   SETST
BADA:   LIA  3                          ; address refused
        JP   SETST
CHK:    LP   &20
        CPIM &53                        ; 'S'
        JRNZM BADH
        LP   &21
        CPIM &58                        ; 'X'
        JRNZM BADH
        LIA  0
        LP   &11
        EXAM
        LP   &22
        LDM
        LP   &11
        ADM
        LP   &23
        LDM
        LP   &11
        ADM
        LP   &24
        LDM
        LP   &11
        ADM
        LP   &25
        LDM
        LP   &11
        ADM
        LP   &26
        LDM
        LP   &11
        ADM
        LP   &27
        LDM
        LP   &11
        ADM
        LP   &28
        LDM
        LP   &11
        ADM
        LP   &11
        CPIM 0
        JRNZM BADH
        LP   &24
        LDM
        LP   &11
        EXAM                            ; temp = length lo
        LP   &25
        LDM
        LP   &11
        ORMA                            ; temp = lo | hi
        JRZM BADH                       ; length 0

; ---- the address range ----------------------------------------------------
        LP   &24
        LDM
        LP   &18
        EXAM                            ; N = length
        LP   &25
        LDM
        LP   &19
        EXAM
        LIA  2
        LIB  0
        LP   &18
        ADB                             ; N = length + 2 (data + CRC)
        JRCM BADA
        LP   &22
        LDM
        LP   &16
        EXAM                            ; load copy
        LP   &23
        LDM
        LP   &17
        EXAM
        LP   &22
        LDM
        LP   &12
        EXAM                            ; E = load
        LP   &23
        LDM
        LP   &13
        EXAM
        LP   &19
        LDM
        EXAB                            ; B = N hi
        LP   &18
        LDM                             ; A = N lo
        LP   &12
        ADB                             ; E = load + N (exclusive end)
        JRCM BADA
        LP   &13
        LDM
        EXAB                            ; B = E hi
        LP   &12
        LDM                             ; A = E lo
        LP   &2C
        SBB                             ; limit - E
        JRCM BADA                       ; E above the limit
        LP   &2F
        LDM
        EXAB
        LP   &2E
        LDM
        LP   &16
        SBB                             ; load - lowest
        JRCM BADA                       ; load below the lowest allowed address

; ---- the data and the 2 CRC bytes -------------------------------------------
        LIQ  &22
        LP   6
        LII  1
        MVW                             ; Y = load
        DY                              ; IYS pre-increments
        LIA  1
        LP   &1A
        EXAM                            ; phase 1
        LP   &19
        LDM
        PUSH                            ; outer count = N hi
        LP   &18
        LDM
        DECA                            ; N lo - 1, carry if N lo was 0
        JRCP DSKIP
        JRP  DOUT
DBRK:   LIA  7                          ; BRK while receiving data
        LP   &29
        EXAM
        JP   EXIT
DOUT:   PUSH                            ; inner count
; the data loop has RXB inline (no CALL / RTN): the time between two bytes is what limits the
; speed, and this saves about a fifth of a bit time over BINRX's CALL RXB / IYS / LOOP
DIN:    LII  8
DWT:   TEST &08
        JRNZM DBRK
        INB
        TSIA &08
        JRZM DWT
        WAIT &24
DLP:   PUSH
        INB
        TSIA &08
        JRZP DSB
        RC
        JRP  DJN
DSB:   SC
        NOPW
        NOPW
DJN:   WAIT &0B
        POP
        SR
        DECI
        JRNZM DLP
        IYS
        LOOP DIN
DSKIP:  LIA  &FF
        LOOP DOUT

; ---- CRC-16/XMODEM over the stored data ---------------------------------------
        LIQ  &22
        LP   4
        LII  1
        MVW                             ; X = load
        DX
        LIA  0
        LP   &14
        LII  1
        FILM                            ; CRC = 0
        LP   &25
        LDM
        PUSH
        LP   &24
        LDM
        DECA
        JRCP CSKIP
COUT:   PUSH
CIN:    IXL                             ; A = next data byte
        LP   &11
        EXAM                            ; temp = byte
        LP   &11
        LDM
        LP   &1B
        EXAM                            ; temp2 = byte
        LP   &15
        LDM
        LP   &1B
        ANMA                            ; temp2 = byte & hi
        LP   &11
        LDM
        LP   &15
        ADM                             ; hi = hi + byte
        LP   &1B
        LDM
        LP   &15
        SBM
        SBM                             ; hi = hi - 2 * (byte & hi) = hi XOR byte
        LII  8
CBIT:   LP   &14
        LDM
        RC
        SL
        EXAM                            ; lo <<= 1
        LP   &15
        LDM
        SL
        EXAM                            ; hi = hi << 1 | carry; carry = old bit 15
        JRNCP CNOP
        LP   &15
        TSIM &10
        JRZP CA1
        SBIM &10
        JRP  CB1
CA1:    ADIM &10
CB1:    LP   &14
        TSIM &01
        JRZP CA2
        SBIM &01
        JRP  CB2
CA2:    ADIM &01
CB2:    LP   &14
        TSIM &20
        JRZP CA3
        SBIM &20
        JRP  CB3
CA3:    ADIM &20                        ; CRC ^= &1021
CB3:
CNOP:   DECI
        JRNZM CBIT
        LOOP CIN
CSKIP:  LIA  &FF
        LOOP COUT
        IXL                             ; the CRC the sender stored, high byte first
        LP   &15
        CPMA
        JRNZP BADC
        IXL
        LP   &14
        CPMA
        JRNZP BADC
        LIA  0
        JRP  SETST
BADC:   LIA  2                          ; CRC wrong
SETST:  LP   &29
        EXAM                            ; status = A

; ---- the way out (all paths) ---------------------------------------------------
EXIT:   LP   &10
        LDM
        STR                             ; R as at entry (drops loop counters, a BRK from inside RXB)
        LP   &29
        CPIM 7
        JRNZP NOMIS
        LP   &1A
        CPIM 1
        JRNZP NOMIS
        LP   &12
        LDM
        LP   &2A
        EXAM                            ; missing = E ...
        LP   &13
        LDM
        LP   &2B
        EXAM
        LP   7
        LDM
        EXAB                            ; B = Y hi
        LP   6
        LDM                             ; A = Y lo
        LP   &2A
        SBB                             ; ... - Y
        LIA  1
        LIB  0
        LP   &2A
        SBB                             ; ... - 1 (Y is the last byte stored)
NOMIS:
        LIP  &5D
        ANIM &F8
        OUTB                            ; SIO lines off
        LIDP RES
        LP   &20
        LII  11
        EXWD                            ; header, status, missing -> result block
        LIDP SAVE
        LP   4
        LIJ  7
        EXBD                            ; BASIC's X,Y,K,L,M,N back
        LP   &1F
        LDM
        LP   1
        EXAM                            ; J
        LP   &1E
        LDM
        LP   0
        EXAM                            ; I
        LP   &1D
        LDM
        LP   3
        EXAM                            ; B
        LP   &1C
        LDM                             ; A
        RTN

; ---- receive one byte: 4800 baud 8N1, line inverted (idle 0, start 1) ----------
; A = byte on return. BRK ends the wait for a start bit.
RXB:    LII  8
RXW:    TEST &08                        ; BRK
        JRNZP BRKX
        INB
        TSIA &08                   ; SIO RD
        JRZM RXW
        WAIT &24
RXL:    PUSH
        INB
        TSIA &08
        JRZP RXS
        RC
        JRP  RXJ
RXS:    SC
        NOPW
        NOPW
RXJ:    WAIT &0B
        POP
        SR
        DECI
        JRNZM RXL
        RTN
BRKX:   LIA  7
        LP   &29
        EXAM
        JP   EXIT

; ---- data (written by the stub, results read by the stub) ----------------------
PARAMS: DB   0, 0                       ; limit lo, hi: data must end at or below this (exclusive end)
        DB   0, 0                       ; lowest load address lo, hi
RES:    DS   12, 0                      ; header (9), status, bytes missing lo, hi
SAVE:   DS   8, 0                       ; X, Y, K, L, M, N of BASIC while the receiver runs
IMG_END:

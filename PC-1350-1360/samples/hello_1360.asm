; ===========================================================
; hello_1360_min.asm - bare-minimum "print a string" for PC-1360.
; Pokes MSG into the LCD text buffer's line 0 (&FD80) and refreshes
; the display - nothing else. Stripped down from hello_1360.asm
; (same folder) at the user's explicit request: no BASIC_EXIT
; register save/restore, no cursor-block hiding, just the string
; going to the LCD.
;
; CONFIRMED WORKING on real hardware (2026-09-11, user-run): text
; printed correctly, no stray cursor-block artifact, clean return to
; the BASIC prompt with no restart.
;
; This drops two things hello_1360.asm's own header explains were
; added on purpose, and both turned out to be unnecessary for a
; program this small/simple:
;   - Ends with a bare RTN instead of BASIC_EXIT. This repo has
;     found OTHER, larger real programs on this device restart
;     instead of returning to BASIC on a bare RTN (see
;     ../../misc/basic_exit_1360.asm's header) - confirmed NOT an
;     issue for this specific program (see above), plausibly because
;     it touches so little CPU/RAM state. Don't assume this means a
;     bare RTN is safe in general on this device - it isn't, for the
;     programs that motivated basic_exit_1360.asm in the first
;     place.
;   - Doesn't hide the cursor block. print_1360.asm's header
;     documents FLUSH_ENTRY (&4004) drawing a solid block at
;     whatever CURSOR_Y (&FD11) happens to hold - confirmed NOT
;     visible here, i.e. CURSOR_Y already holds a harmless value
;     (row 0-3, likely wherever BASIC's own last PRINT left it, not
;     overlapping this program's own text) at least in the tested
;     scenario (calling this from a fresh, otherwise-idle BASIC
;     prompt). Not guaranteed if the cursor were parked at a row
;     this message actually occupies.
;
; No local PC-1360 MAME/ROM setup (see ../../README.md), so this was
; never run in an emulator - assembled clean, then confirmed working
; directly on real hardware (2026-09-11, see above). The buffer-write
; + bank-1 flush technique itself is the same one confirmed working
; on real hardware in print_1360.asm's PRINT_LINE (2026-08) - see
; that file's header for the full story.
; ===========================================================

ORG &E030

TEXT_LINE0  EQU &FD80          ; 24x4 text buffer, line 0 (top-left)
ROM_BANK    EQU &3400          ; main RAM/port: ROM bank select (0-7)
FLUSH_ENTRY EQU &4004          ; ROM bank 1: refresh LCD from buffer, A=4

REG_XL      EQU &04            ; internal RAM: X register, low byte
REG_XH      EQU &05            ; internal RAM: X register, high byte
REG_YL      EQU &06            ; internal RAM: Y register, low byte
REG_YH      EQU &07            ; internal RAM: Y register, high byte

START:
;		Move address of MSG to X-register
		LIA LB@MSG      		; A := low byte of MSG's address
		LP REG_XL       		; select internal register 4 (P := 4) — this is X's low byte
		EXAM            		; A ↔ (P): writes A into register 4, i.e. X_low := MSG's low byte
		LIA HB@MSG      		; A := high byte of MSG's address
		LP REG_XH       		; P := 5 — X's high byte
		EXAM            		; X_high := MSG's high byte
		DX              		; X := X - 1  (and copies X into DP as a side effect)

;		Move address of the 1st LCD text line (line 0) to Y-register
		LIA LB@TEXT_LINE0
		LP REG_YL
		EXAM             		; Y_low := TEXT_LINE0 low byte
		LIA HB@TEXT_LINE0
		LP REG_YH
		EXAM             		; Y_high := TEXT_LINE0 high byte
		DY               		; Y := Y - 1, same pre-decrement reasoning for IYS


;		Copy characters of MSG to LCD 1st line memory area 
LOOP:
		IXL          			; X := X+1, DP := X, A := (DP)  -- i.e. A := next source char
		CPIA 0       			; compare A against the immediate value 0 (sets zero flag)
		JRZP FLUSH   			; if zero flag set, jump FORWARD to FLUSH
		IYS          			; Y := Y+1, DP := Y, (DP) := A  -- i.e. write A to dest, advance Y
		JRM LOOP     			; jump BACKWARD to LOOP (unconditional)

FLUSH:
		LIA 1					; Select ROM bank 1
		LIDP ROM_BANK   		; DP := &3400 (the bank-select port), and side-loads high byte into H
		STD             		; (DP) := A  -> writes 1 to &3400, switching in ROM bank 1
		LIA 4					; 4 = output all four lines
		CALL FLUSH_ENTRY  		; calls &4004 (only valid while bank 1 is switched in) with A=4
		CLRA
		LIDP ROM_BANK
		STD               		; writes 0 to &3400, switching back to bank 0
		RTN               		; return to BASIC

MSG: DB "HELLO POCKET PC",0

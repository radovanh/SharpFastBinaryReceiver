@echo off
rem Make a plain .sxb for SXRECV1600 on the PC-1600 (leading FFh = ROM binary mode, no escaping); needs Python 3:
rem   bin2sxb prog.bin C300 --exec C300       -> prog.sxb
if "%~2"=="" (
  echo usage: bin2sxb FILE.bin ADDR [--exec ADDR] [-o OUT.sxb]   addresses in hex, e.g. C300
  exit /b 1
)
python "%~dp0bin2sxe.py" %* --plain

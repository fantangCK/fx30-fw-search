@echo off
rem FX30 QEMU one-click launcher (Windows side)
rem Double-click or run in terminal. QEMU window appears on desktop in a few seconds.
wsl -d Ubuntu -u root /root/fx30-start.sh %*
echo.
echo QEMU is booting. Open an Ubuntu terminal and run: sudo python3 /root/keypad.py
echo The camera UI appears in the "Sony FX30 - experimental LCD" window after a few minutes.
pause

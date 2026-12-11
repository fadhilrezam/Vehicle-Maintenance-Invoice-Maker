@echo off
title Generator Invoice Service Motor - Localhost
cd /d "%~dp0"
echo ================================================================
echo  Menjalankan Generator Invoice Service Motor di Localhost...
echo  URL: http://localhost:8000
echo  Jangan tutup jendela ini selama menggunakan aplikasi.
echo ================================================================
start "" "http://localhost:8000"
python app.py
pause

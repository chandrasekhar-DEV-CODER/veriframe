@echo off
cd /d D:\veriframe
start "VeriFrame Server" cmd /k "cd /d D:\veriframe\server && npm start"
ping -n 3 127.0.0.1 >nul
start "VeriFrame Client" cmd /k "cd /d D:\veriframe\client && npm run dev"
echo Workbench URL: http://127.0.0.1:5173
echo API Health URL: http://127.0.0.1:5050/api/health

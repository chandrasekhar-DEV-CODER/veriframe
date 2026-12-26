@echo off
setlocal
cd /d D:\veriframe
echo Starting VeriFrame Control Plane (Express :5050) and Workbench UI (Vite :5173)...
start "VeriFrame Server (5050)" cmd /k "cd /d D:\veriframe\server && npm start"
timeout /t 2 /nobreak > nul
start "VeriFrame Client (5173)" cmd /k "cd /d D:\veriframe\client && npm run dev"
echo Workbench URL: http://127.0.0.1:5173
echo API Health URL: http://127.0.0.1:5050/api/health

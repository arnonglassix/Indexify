@echo off
title HOLYCOW INDEX 2.0
cd /d "C:\Users\arnonl\Desktop\tovanot\gamida"
echo ========================================================
echo   Starting HOLYCOW INDEX 2.0 (Backend, PGVector & MCP)
echo ========================================================
echo   - Web Admin Portal:   http://127.0.0.1:8777/portal/
echo   - Glassix MCP Server: http://127.0.0.1:8777/mcp
echo   - API Documentation:  http://127.0.0.1:8777/docs
echo ========================================================
"C:\Users\arnonl\AppData\Local\Programs\Python\Python312\python.exe" holycow_index.py serve
pause

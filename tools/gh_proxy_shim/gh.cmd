@echo off
rem Process-scoped proxy shim for gh (cmd / PowerShell).
rem The real binary must be installed next to this script as gh-real.exe.
setlocal
if not defined GH_PROXY_URL set "GH_PROXY_URL=http://127.0.0.1:28090"
if not defined HTTPS_PROXY set "HTTPS_PROXY=%GH_PROXY_URL%"
if not defined HTTP_PROXY set "HTTP_PROXY=%GH_PROXY_URL%"
if not defined NO_PROXY set "NO_PROXY=127.0.0.1,localhost,::1"
"%~dp0gh-real.exe" %*
exit /b %ERRORLEVEL%

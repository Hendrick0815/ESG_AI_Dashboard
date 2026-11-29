@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Tag frozen thesis version: thesis-v3-2026-10-20 ===
echo Run start_auto_push.bat first so the latest files are committed.
git tag -a thesis-v3-2026-10-20 -m "Thesis v3 frozen: dedup TPEx-to-TWSE listing switch, valuation available next trading day (run_id thesis_2026-10-20_v3)"
if errorlevel 1 (
  echo Tag already exists or git error. Nothing changed.
) else (
  git push origin thesis-v3-2026-10-20
  echo Done. The tag is now on GitHub.
)
pause

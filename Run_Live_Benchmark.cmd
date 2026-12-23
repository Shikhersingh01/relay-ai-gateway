@echo off
setlocal
cd /d "%~dp0"
echo Relay - live local benchmark
echo This will pull only missing Qwen2.5 0.5B and 3B weights in Ollama.
echo It runs the benchmark and refreshes local release files. It never publishes.
python run_live.py
if errorlevel 1 echo The live benchmark did not finish. Check reports\live_status.json.
pause

param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $env:USERPROFILE 'Softwares\miniconda\envs\test\python.exe'
Push-Location $PSScriptRoot
try {
@'
import os,sys,subprocess
from scripts.local_dev import isolated_environment
env,state=isolated_environment('serve',True)
print('App test backend: virtual device, real DeepSeek when configured.',flush=True)
print('Persistent test state: '+str(state),flush=True)
print('Configure DeepSeek Flash in the App AI settings, or inherit DEEPSEEK_API_KEY.',flush=True)
raise SystemExit(subprocess.call([sys.executable,'-m','uvicorn','app.main:app','--host','0.0.0.0','--port',sys.argv[1]],env=env))
'@ | & $taskPython - $Port
} finally { Pop-Location }

param([string]$PythonPath = '', [string]$Prefix = '')
$ErrorActionPreference = 'Stop'
$backendRoot = Split-Path -Parent $PSScriptRoot
if (-not $PythonPath) { $PythonPath = Join-Path $env:USERPROFILE 'Softwares\miniconda\envs\test\python.exe' }
if (-not $Prefix) { $Prefix = Join-Path $backendRoot '.local-dev\native-solvespace' }
$nativePython = Join-Path $Prefix 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $nativePython)) {
    & $PythonPath -m venv $Prefix
    if ($LASTEXITCODE -ne 0) { throw 'Native solver environment creation failed.' }
}
& $nativePython -m pip install 'slvs==3.2'
if ($LASTEXITCODE -ne 0) { throw 'SolveSpace installation failed.' }
& $nativePython -c "import slvs; print('SolveSpace binding ready:', slvs.__file__)"
exit $LASTEXITCODE

# release.yml 과 같은 고정 Python 을 받아 PATH 에 넣는다.
param([string]$Repo = '.')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$pin = Get-Content (Join-Path $Repo 'tools/release-python.json') -Raw | ConvertFrom-Json
$archive = Join-Path $env:RUNNER_TEMP 'ssak-capture-python.tar.gz'
$install = Join-Path $env:RUNNER_TEMP 'ssak-capture-python'
Invoke-WebRequest -Uri $pin.source -OutFile $archive
if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pin.sha256) { throw 'Python runtime SHA-256 mismatch' }
New-Item -ItemType Directory -Path $install | Out-Null
tar.exe -xzf $archive -C $install
if ($LASTEXITCODE -ne 0) { throw 'Python runtime extraction failed' }
$pythonDir = Join-Path $install 'python'
$version = & (Join-Path $pythonDir 'python.exe') -c 'import platform, ssl; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $version -cne $pin.version) { throw 'Unexpected Python runtime version' }
$pythonDir | Out-File $env:GITHUB_PATH -Append -Encoding utf8

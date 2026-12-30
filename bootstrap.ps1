$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-StudioStep {
    param([string]$Command, [string[]]$Parameters)
    # Windows PowerShell can promote redirected native warnings to terminating errors. Use the native exit status instead.
    $ErrorActionPreference = "Continue"
    & $Command @Parameters
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}
foreach ($tool in 'python','node','npm.cmd','podman') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {throw "Install $tool first. See README.md."}
}
$pyVersion=(Get-Content .python-version -Raw).Trim()
$nodeVersion=(Get-Content .node-version -Raw).Trim()
if ((python --version) -ne "Python $pyVersion" -or (node -v) -ne "v$nodeVersion") {throw "Use Python $pyVersion and Node $nodeVersion. See README.md."}
Invoke-StudioStep podman @('compose','version')
podman info --format '{{.Version.Version}}'
if ($LASTEXITCODE -ne 0) {throw 'Start Podman with podman machine start and retry.'}
Invoke-StudioStep python @('init_env.py')
if (-not (Test-Path .venv/Scripts/python.exe)) {Invoke-StudioStep python @('-m','venv','.venv')}
$python = '.venv/Scripts/python.exe'
Invoke-StudioStep $python @('-m','pip','install','-r','requirements.txt')
Invoke-StudioStep npm.cmd @('ci','--prefix','.','--ignore-scripts')
Invoke-StudioStep podman @('compose','-p','marketingstudio','up','-d')
Invoke-StudioStep $python @('probe.py')
Invoke-StudioStep $python @('manage.py','migrate','--noinput')
Invoke-StudioStep $python @('provision.py')
Invoke-StudioStep $python @('-m','studio.setup')
Write-Output 'Ready. Start web, dispatch and worker as described in README.md.'

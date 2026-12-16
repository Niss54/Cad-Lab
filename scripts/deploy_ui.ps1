# builds the UI on the laptop and serves it from the GX10's API (api/main.py serves ui/dist at /)
# usage, from the repo root: powershell -ExecutionPolicy Bypass -File scripts/deploy_ui.ps1
$ErrorActionPreference = 'Stop'
$Gx10 = 'asus@169.233.72.176'
$RemoteDist = 'caliper-api/ui/dist'
$Ui = Join-Path (Split-Path $PSScriptRoot -Parent) 'ui'
$Dist = Join-Path $Ui 'dist'

Push-Location $Ui
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'npm run build failed' }
} finally {
    Pop-Location
}

# copy the new build over the old one
ssh $Gx10 "mkdir -p $RemoteDist"
if ($LASTEXITCODE -ne 0) { throw "can't reach $Gx10" }
scp -r -q $Dist "${Gx10}:caliper-api/ui/"
if ($LASTEXITCODE -ne 0) { throw 'copying ui/dist to the GX10 failed' }

# then delete, one by one, the old files the new build doesn't have (old hashed assets)
# (PowerShell names ignore case, so these must not reuse $RemoteDist's name)
$builtFiles = Get-ChildItem $Dist -Recurse -File | ForEach-Object { './' + $_.FullName.Substring($Dist.Length + 1).Replace('\', '/') }
$servedFiles = ssh $Gx10 "cd $RemoteDist && find . -type f"
$stale = @($servedFiles | Where-Object { $_ -and ($builtFiles -notcontains $_) -and $_ -match '^\./[A-Za-z0-9_./-]+$' -and $_ -notmatch '\.\.' })
if ($stale.Count -gt 0) {
    ssh $Gx10 "cd $RemoteDist && rm -- $($stale -join ' ')"
    if ($LASTEXITCODE -ne 0) { throw 'removing old build files failed' }
}
Write-Host "Copied $($builtFiles.Count) files, removed $($stale.Count) old ones."

# the API only mounts ui/dist when it starts, so restart just the "api" tmux session
ssh $Gx10 'tmux kill-session -t =api 2>/dev/null; cd ~/caliper-api && for i in $(seq 1 20); do curl -s -m 1 -o /dev/null localhost:8080/twins || break; sleep 0.5; done; bash scripts/start_api.sh'
if ($LASTEXITCODE -ne 0) { throw 'restarting the API failed; check ~/caliper-api.log on the GX10' }

Write-Host ''
Write-Host 'Caliper UI: http://169.233.72.176:8080/'
Write-Host 'On the GX10 itself: http://localhost:8080/'

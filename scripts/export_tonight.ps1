# copies tonight's results and artifacts from the GX10 to this laptop (Windows PowerShell 5.1)
# usage, from the repo root:  powershell -ExecutionPolicy Bypass -File scripts/export_tonight.ps1 -DryRun
#   -DryRun (or -WhatIf) prints the sizes and the scp commands and copies nothing; leave it off to copy
[CmdletBinding(SupportsShouldProcess = $true)]
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'
$dry = $DryRun -or $WhatIfPreference
$Gx10 = 'asus@169.233.72.176'
$Dest = 'C:\Users\shikh\caliper\export\2026-10-10'
# what to copy: local folder name -> path under the GX10 user's home
$Sources = [ordered]@{
    'caliper_eval_results'      = 'caliper/eval/results'
    'caliper-eval_eval_results' = 'caliper-eval/eval/results'
    'caliper-api_runs'          = 'caliper-api/artifacts/runs'
    'caliper-api_reviews'       = 'caliper-api/artifacts/reviews'
    'caliper_review'            = 'caliper/artifacts/review'
    'caliper_loop_stats'        = 'caliper/artifacts/loop_stats'
    'caliper_e1'                = 'caliper/artifacts/e1'
}
$RunsLimit = 2GB

if ($dry) { Write-Host 'DRY RUN: nothing will be copied' }
Write-Host "From $Gx10 to $Dest"
Write-Host ''

# 1. sizes, over ssh (du only reads)
$paths = ($Sources.Values -join ' ')
$sizes = @{}
$bytes = @{}
$lines = ssh $Gx10 "cd ~; for d in $paths; do if [ -d `$d ]; then printf '%s\t%s\t%s\n' `$d `$(du -sh `$d | cut -f1) `$(du -sb `$d | cut -f1); else printf '%s\t-\t-1\n' `$d; fi; done"
if ($LASTEXITCODE -ne 0) { throw "can't reach $Gx10" }
foreach ($line in $lines) {
    $parts = $line -split "`t"
    $sizes[$parts[0]] = $parts[1]
    $bytes[$parts[0]] = [int64]$parts[2]
}
Write-Host 'Sizes on the GX10:'
foreach ($name in $Sources.Keys) {
    $src = $Sources[$name]
    $shown = if ($bytes[$src] -lt 0) { 'missing' } else { $sizes[$src] }
    Write-Host ('  {0,-8} {1}' -f $shown, $src)
}
Write-Host ''

# 2. copy each folder (scp -p keeps the GX10's file times, so the checklist shows when things were made)
$report = [ordered]@{}
if (-not $dry) { New-Item -ItemType Directory -Force -Path $Dest | Out-Null }
foreach ($name in $Sources.Keys) {
    $src = $Sources[$name]
    $target = Join-Path $Dest $name
    if ($bytes[$src] -lt 0) {
        $report[$name] = 'missing on the GX10, nothing to copy'
        continue
    }
    if (Test-Path $target) {
        $report[$name] = 'already here, skipped (move it away to export it again)'
        continue
    }
    if ($src -eq 'caliper-api/artifacts/runs' -and $bytes[$src] -gt $RunsLimit) {
        # too big: only the event logs, plus the STLs of designs that passed (named in those logs)
        $report[$name] = "only event logs + passed designs' STLs: the folder is $($sizes[$src]), over 2 GB"
        Write-Host "scp -p ${Gx10}:caliper-api/artifacts/runs/*.jsonl $target\"
        $stls = ssh $Gx10 "cd ~/caliper-api/artifacts; grep -ho 'design_id.:.[A-Za-z0-9_-]*' runs/*.jsonl | grep -o '[A-Za-z0-9_-]*$' | sort -u | while read d; do [ -f `$d.stl ] && echo `$d.stl; done"
        foreach ($stl in $stls) { Write-Host "scp -p ${Gx10}:caliper-api/artifacts/$stl $target\" }
        if (-not $dry) {
            New-Item -ItemType Directory -Force -Path $target | Out-Null
            scp -p "${Gx10}:caliper-api/artifacts/runs/*.jsonl" "$target\"
            foreach ($stl in $stls) { scp -p "${Gx10}:caliper-api/artifacts/$stl" "$target\" }
        }
        continue
    }
    Write-Host "scp -rp ${Gx10}:$src $target"
    if (-not $dry) {
        scp -rpq "${Gx10}:$src" "$target"
        if ($LASTEXITCODE -ne 0) { $report[$name] = "scp failed (exit $LASTEXITCODE)"; continue }
    }
    $report[$name] = if ($dry) { 'would copy' } else { 'copied' }
}

# 3. the best passed STL for 01_zenscreen_stand: the loop only writes STLs for designs that passed, and the task's
# objective is least material, so "best" is the smallest volume. Whether the ZenScreen twin was still the
# placeholder comes from git: the run's recorded commit if runs.jsonl has it, else the last twin commit before the file
$pick = @'
import json, re, subprocess, time
from pathlib import Path
import trimesh
home = Path.home()
repo = home / "caliper"
def git(*args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).stdout.strip()
found = []
for p in sorted((repo / "artifacts" / "eval").glob("*01_zenscreen_stand*.stl")):
    try:
        found.append((abs(trimesh.load(p, force="mesh").volume), p))
    except Exception as e:
        print(json.dumps({"skip": str(p), "why": str(e)[:200]}))
if not found:
    print(json.dumps({"found": 0}))
    raise SystemExit
volume, best = min(found)
run_id = re.sub(r"-d\d+i\d+$", "", best.stem)
commit, basis = None, "file time"
runs = repo / "eval" / "results" / "runs.jsonl"
if runs.is_file():
    for line in runs.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("run_id") == run_id and row.get("commit"):
            commit, basis = row["commit"], "the run's recorded commit"
if commit is None:
    mtime = best.stat().st_mtime
    for entry in git("log", "--format=%H %ct", "--", "twins/library/zenscreen.json").splitlines():
        sha, ct = entry.split()
        if int(ct) <= mtime:
            commit = sha
            break
name = None
if commit:
    try:
        name = json.loads(git("show", f"{commit}:twins/library/zenscreen.json"))["name"]
    except ValueError:
        name = None
# was it checked under the back-rest rule? the run's own commit says for sure; a file time can only say "before"
rest_rule = git("log", "-1", "--format=%H %ct", "--grep=realistic back-rest rule").split()
checked = None
if rest_rule and basis == "the run's recorded commit":
    checked = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", rest_rule[0], commit]).returncode == 0
elif rest_rule and best.stat().st_mtime < int(rest_rule[1]):
    checked = False
print(json.dumps({
    "found": len(found), "path": str(best.relative_to(home)), "volume_mm3": round(volume), "grams_pla": round(volume / 1000 * 1.24, 1),
    "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(best.stat().st_mtime)),
    "twin_name": name, "placeholder": name is None or "PLACEHOLDER" in name, "basis": basis,
    "back_rest_rule": checked,
}))
'@
Write-Host ''
Write-Host 'Best passed STL for 01_zenscreen_stand:'
$answer = $pick | ssh $Gx10 '~/caliper-venv/bin/python -'
$best = $null
foreach ($line in $answer) {
    $item = $line | ConvertFrom-Json
    if ($item.skip) { Write-Host "  skipped $($item.skip): $($item.why)"; continue }
    $best = $item
}
if ($null -eq $best -or $best.found -eq 0) {
    Write-Host '  none: no passed 01_zenscreen_stand STL in ~/caliper/artifacts/eval'
    $report['best_zenscreen_stand'] = 'none found'
} else {
    $file = if ($best.placeholder) { 'best_zenscreen_stand_placeholder_twin.stl' } else { 'best_zenscreen_stand.stl' }
    $twin = if ($best.twin_name) { $best.twin_name } else { 'unknown' }
    Write-Host "  ~/$($best.path): $($best.volume_mm3) mm3 = $($best.grams_pla) g PLA solid, made $($best.made), best of $($best.found)"
    Write-Host "  twin at the time ($($best.basis)): $twin"
    if ($best.placeholder) { Write-Host '  PLACEHOLDER TWIN: sized for a made-up screen, do not print it' }
    if ($best.back_rest_rule -eq $false) { Write-Host '  made before the back-rest rule: it may not really hold the screen' }
    if ($null -eq $best.back_rest_rule) { Write-Host '  unknown whether it was checked under the back-rest rule' }
    Write-Host "scp -p ${Gx10}:$($best.path) $Dest\$file"
    if (-not $dry) {
        scp -pq "${Gx10}:$($best.path)" "$Dest\$file"
        if ($LASTEXITCODE -ne 0) { $report['best_zenscreen_stand'] = 'scp failed' } else { $report['best_zenscreen_stand'] = "copied as $file" }
    } else {
        $report['best_zenscreen_stand'] = "would copy as $file"
    }
}

# 4. checklist
Write-Host ''
Write-Host 'Checklist:'
foreach ($name in $report.Keys) {
    $target = Join-Path $Dest $name
    $line = '  {0,-27} {1}' -f $name, $report[$name]
    if (-not $dry -and (Test-Path $target -PathType Container)) {
        $files = @(Get-ChildItem $target -Recurse -File)
        $newest = if ($files.Count) { ($files | Sort-Object LastWriteTime | Select-Object -Last 1).LastWriteTime.ToString('yyyy-MM-dd HH:mm') } else { '-' }
        $line += ", $($files.Count) files, newest $newest"
    }
    Write-Host $line
}
if ($dry) { Write-Host ''; Write-Host 'Dry run: run it again without -DryRun to copy.' }

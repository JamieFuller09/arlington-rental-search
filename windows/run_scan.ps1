# One scan: pull latest criteria, scan, alert Discord, publish results to the page.
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = "logs\scan.log"
"=== $(Get-Date -Format s) ===" | Out-File -Append $log
git pull --rebase --autostash -q 2>&1 | Out-File -Append $log
$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $py -m scraper.run 2>&1 | Out-File -Append $log
git add docs/listings.json
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
  git commit -q -m "Update listings" 2>&1 | Out-File -Append $log
  git push -q 2>&1 | Out-File -Append $log
}
# keep the log small
if ((Get-Item $log).Length -gt 1MB) { Get-Content $log -Tail 2000 | Set-Content $log }

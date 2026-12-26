<#
.SYNOPSIS
  CIRCUIT local MCP installer wrapper for Windows PowerShell.
.DESCRIPTION
  Delegates to install/install.py (stdlib-only). Never modifies configs without consent
  unless -Yes is explicitly supplied. Always creates timestamped backups before edits.
#>
param(
  [ValidateSet("install", "upgrade", "uninstall", "check")]
  [string]$Action = "install",
  [string]$Clients = "",
  [switch]$DryRun,
  [switch]$Yes
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
  $Py = (Get-Command python -ErrorAction Stop).Source
}

$ArgsList = @((Join-Path $PSScriptRoot "install.py"), $Action, "--repo-root", $RepoRoot)
if ($Clients) { $ArgsList += @("--clients", $Clients) }
if ($DryRun) { $ArgsList += "--dry-run" }
if ($Yes) { $ArgsList += "--yes" }

& $Py @ArgsList
exit $LASTEXITCODE

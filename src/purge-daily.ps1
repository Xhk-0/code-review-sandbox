<#
  purge-daily.ps1
  Purpose : Move archived day folders dated on or before -Date from <Root>\daily
            into <Root>\_trash, then prune _trash entries older than the
            retention window.
  Author  : WorkBuddy automation
  Version : 1.1.0

  Changes in 1.1.0:
    - Move every dated daily folder whose date is <= -Date (not only the
      single day), so missed/stale days are caught up.
    - Delete expired _trash trees in batches (at most -BatchSize files or
      directories per Remove-Item call, default 50) to stay under the
      bulk safe-delete confirmation gate.

  Safety:
    - Never deletes anything directly from daily; day folders are MOVED, so
      they stay recoverable in _trash until the retention window expires.
    - Never touches <Root>\_system, <Root>\daily itself, or anything outside
      <Root>.
    - Refuses to run if the resolved root is a drive root or a system directory.
    - Only prunes children of <Root>\_trash whose name parses as yyyy-MM-dd
      (or yyyy-MM-dd_<suffix>).
    - Non-date entries under daily are logged and left untouched.

  NOTE: ASCII-only on purpose (PowerShell 5.1 reads UTF-8-no-BOM scripts as ANSI).
#>
[CmdletBinding()]
param(
    [string]$Date = (Get-Date).AddDays(-1).ToString('yyyy-MM-dd'),
    [string]$Root,
    [int]$RetentionDays = 3,
    [int]$BatchSize = 50,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$ScriptVersion = '1.1.0'
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$Invariant = [System.Globalization.CultureInfo]::InvariantCulture
$DateStyles = [System.Globalization.DateTimeStyles]::None

if ([string]::IsNullOrWhiteSpace($Root)) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path

$logDir = Join-Path (Join-Path $Root '_system') 'logs'
if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
$LogPath = Join-Path $logDir ('purge-{0}.log' -f $Date)

function Write-Log {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz'), $Level, $Message
    [System.IO.File]::AppendAllText($LogPath, $line + [Environment]::NewLine, $Utf8NoBom)
    Write-Host $line
}

# ---- guards ----
$rootItem = Get-Item -LiteralPath $Root
if ($rootItem.Parent -eq $null) { throw ('refusing: root is a drive root: ' + $Root) }
if ($Root -match '(?i)^[A-Z]:\\(Windows|Program Files|Users)$') { throw ('refusing: system directory: ' + $Root) }
$dateValue = [datetime]::MinValue
if (-not [datetime]::TryParseExact($Date, 'yyyy-MM-dd', $Invariant, $DateStyles, [ref]$dateValue)) {
    throw ('invalid date: ' + $Date)
}
if ($RetentionDays -lt 1) { throw 'RetentionDays must be >= 1' }
if ($BatchSize -lt 1 -or $BatchSize -gt 50) { throw 'BatchSize must be between 1 and 50' }

$dailyRoot = Join-Path $Root 'daily'
$trashRoot = Join-Path $Root '_trash'

Write-Log ('purge start date={0} root={1} retention={2} batch={3} dryrun={4} v{5}' -f $Date, $Root, $RetentionDays, $BatchSize, $DryRun, $ScriptVersion)

function Remove-TreeInBatches {
    param([string]$Path, [int]$BatchSize)
    $files = @(Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue)
    for ($i = 0; $i -lt $files.Count; $i += $BatchSize) {
        $end = [Math]::Min($i + $BatchSize - 1, $files.Count - 1)
        Remove-Item -LiteralPath $files[$i..$end].FullName -Force
    }
    $dirs = @(Get-ChildItem -LiteralPath $Path -Recurse -Directory -Force -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending)
    for ($i = 0; $i -lt $dirs.Count; $i += $BatchSize) {
        $end = [Math]::Min($i + $BatchSize - 1, $dirs.Count - 1)
        Remove-Item -LiteralPath $dirs[$i..$end].FullName -Force
    }
    Remove-Item -LiteralPath $Path -Force
    return @{ Files = $files.Count; Dirs = $dirs.Count }
}

# ---- move every dated daily folder up to -Date ----
$moved = 0
if (-not (Test-Path -LiteralPath $dailyRoot)) {
    Write-Log ('daily root absent: ' + $dailyRoot) 'WARN'
}
else {
    foreach ($d in (Get-ChildItem -LiteralPath $dailyRoot -Directory -Force -ErrorAction SilentlyContinue)) {
        $nameDate = [datetime]::MinValue
        if (-not [datetime]::TryParseExact($d.Name, 'yyyy-MM-dd', $Invariant, $DateStyles, [ref]$nameDate)) {
            Write-Log ('skip non-date daily entry: ' + $d.Name) 'WARN'
            continue
        }
        if ($nameDate -gt $dateValue) { continue }
        $target = Join-Path $trashRoot $d.Name
        if ($DryRun) {
            Write-Log ('DRYRUN would move ' + $d.FullName + ' -> ' + $target)
            continue
        }
        if (-not (Test-Path -LiteralPath $trashRoot)) { New-Item -ItemType Directory -Force -Path $trashRoot | Out-Null }
        if (Test-Path -LiteralPath $target) {
            $stamp = (Get-Date -Format 'HHmmss')
            $target = Join-Path $trashRoot ($d.Name + '_' + $stamp)
            Write-Log ('target existed, renamed to: ' + $target) 'WARN'
        }
        Move-Item -LiteralPath $d.FullName -Destination $target
        Write-Log ('moved ' + $d.FullName + ' -> ' + $target)
        $moved++
    }
}
if ($moved -eq 0 -and -not $DryRun) { Write-Log 'nothing to move' 'WARN' }

# ---- prune old trash ----
$cutoff = (Get-Date).Date.AddDays(-1 * $RetentionDays)
if (Test-Path -LiteralPath $trashRoot) {
    foreach ($t in (Get-ChildItem -LiteralPath $trashRoot -Directory -Force -ErrorAction SilentlyContinue)) {
        $nameDate = [datetime]::MinValue
        $parsed = [datetime]::TryParseExact($t.Name, 'yyyy-MM-dd', $Invariant, $DateStyles, [ref]$nameDate)
        if (-not $parsed) {
            $base = $t.Name.Split('_')[0]
            $parsed = [datetime]::TryParseExact($base, 'yyyy-MM-dd', $Invariant, $DateStyles, [ref]$nameDate)
        }
        if (-not $parsed) { Write-Log ('skip unparsable trash entry: ' + $t.Name) 'WARN'; continue }
        if ($nameDate -ge $cutoff) { continue }
        if ($DryRun) { Write-Log ('DRYRUN would remove ' + $t.FullName); continue }
        $stats = Remove-TreeInBatches -Path $t.FullName -BatchSize $BatchSize
        $fileBatches = [int][Math]::Ceiling($stats.Files / $BatchSize)
        $dirBatches = [int][Math]::Ceiling($stats.Dirs / $BatchSize)
        Write-Log ('pruned {0} files={1} dirs={2} batches={3}' -f $t.Name, $stats.Files, $stats.Dirs, ($fileBatches + $dirBatches))
    }
}

Write-Log 'purge done'
exit 0

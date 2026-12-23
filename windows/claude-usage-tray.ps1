# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
<#
.SYNOPSIS
Claude and optional Codex plan usage in the Windows notification area. The icon shows the
selected service's 5-hour limit; the menu shows enabled services and Claude sessions.

.DESCRIPTION
Reads `claude_usage.py report --json` and, when installed, `codex_usage.py report --json`.
Claude is polled every PollSeconds; Codex about every two minutes. Windows PowerShell 5.1 or
later, no modules.

The tray icon itself is not yet tested on Windows. -Print runs everything except it, and works
anywhere.

.EXAMPLE
powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File claude-usage-tray.ps1

.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File claude-usage-tray.ps1 -Print
#>
param(
    # The recorder, where the README's Windows steps put it.
    [string]$Script = (Join-Path $env:LOCALAPPDATA 'claude-usage\claude_usage.py'),
    # How to run it: py if the Python launcher is installed, else python.
    [string]$Python = '',
    [string]$CodexScript = (Join-Path $env:LOCALAPPDATA 'claude-usage\codex_usage.py'),
    [int]$PollSeconds = 30,
    # Print what the icon, tooltip and menu would show, once, and exit.
    [switch]$Print
)

# Same thresholds as the Plasma widget.
$WarnAt = 70
$CriticalAt = 90
# The report layout this script reads; claude_usage.py bumps it only for incompatible changes.
$ReportVersion = 1
$SettingsPath = Join-Path $env:LOCALAPPDATA 'claude-usage\tray-settings.json'

function Read-Settings {
    $settings = [pscustomobject]@{ ShowClaude = $true; ShowCodex = $true; IconSource = 'claude' }
    if (Test-Path -LiteralPath $SettingsPath) {
        try {
            $saved = Get-Content -LiteralPath $SettingsPath -Raw | ConvertFrom-Json
            if ($null -ne $saved.ShowClaude) { $settings.ShowClaude = [bool]$saved.ShowClaude }
            if ($null -ne $saved.ShowCodex) { $settings.ShowCodex = [bool]$saved.ShowCodex }
            if ($saved.IconSource -in @('claude', 'codex')) { $settings.IconSource = $saved.IconSource }
        } catch { }
    }
    return $settings
}

function Save-Settings {
    $folder = Split-Path -Parent $SettingsPath
    if (-not (Test-Path -LiteralPath $folder)) { New-Item -ItemType Directory -Path $folder -Force | Out-Null }
    $script:settings | ConvertTo-Json -Compress | Set-Content -LiteralPath $SettingsPath -Encoding UTF8
}

$script:settings = Read-Settings

# Kept ASCII: Windows PowerShell 5.1 reads a script without a BOM in the ANSI code page.
$Dot = " $([char]0x00B7) "
$Dash = [string][char]0x2014
$About = [string][char]0x2248

if (-not $Python) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $Python = 'py' } else { $Python = 'python' }
}

# --- the report --------------------------------------------------------------------------------

function Get-Now {
    [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
}

# @{ Report = the parsed report or $null; Error = '' or what went wrong }
function Get-Report {
    if (-not (Test-Path -LiteralPath $Script)) {
        return @{ Report = $null; Error = "claude_usage.py not found at $Script (README, part 1)" }
    }
    try {
        $lines = & $Python $Script report --json 2>&1 | ForEach-Object { "$_" }
    } catch {
        return @{ Report = $null; Error = "cannot run ${Python}: $($_.Exception.Message)" }
    }
    if ($LASTEXITCODE -ne 0) {
        return @{ Report = $null; Error = "report exited with ${LASTEXITCODE}: $($lines -join ' ')" }
    }
    try {
        $report = ($lines -join "`n") | ConvertFrom-Json
    } catch {
        return @{ Report = $null; Error = "unreadable report: $($_.Exception.Message)" }
    }
    if ($report.version -ne $ReportVersion) {
        return @{ Report = $null; Error = "claude-usage reports version $($report.version), this script reads ${ReportVersion}: upgrade both" }
    }
    return @{ Report = $report; Error = '' }
}

function Get-CodexReport {
    if (-not (Test-Path -LiteralPath $CodexScript)) {
        return @{ Report = $null; Error = 'codex_usage.py helper is not installed' }
    }
    try { $lines = & $Python $CodexScript report --json 2>&1 | ForEach-Object { "$_" } }
    catch { return @{ Report = $null; Error = "cannot run ${Python}: $($_.Exception.Message)" } }
    if ($LASTEXITCODE -ne 0) { return @{ Report = $null; Error = "Codex helper exited with ${LASTEXITCODE}: $($lines -join ' ')" } }
    try { $report = ($lines -join "`n") | ConvertFrom-Json }
    catch { return @{ Report = $null; Error = 'unreadable Codex report' } }
    if ($report.version -ne 1) { return @{ Report = $null; Error = 'incompatible codex-usage report' } }
    if (-not $report.available) { return @{ Report = $null; Error = [string]$report.error } }
    return @{ Report = $report; Error = '' }
}

# --- text, as in the widget's format.js --------------------------------------------------------

function ConvertFrom-Epoch($Ts) {
    [DateTimeOffset]::FromUnixTimeMilliseconds([long]([double]$Ts * 1000)).LocalDateTime
}

function Round-Half-Up([double]$X) {
    [math]::Round($X, [MidpointRounding]::AwayFromZero)
}

# "4d 3h", "2h 13m", "47m", "<1m"
function Format-Duration([double]$Seconds) {
    $s = [math]::Max(0, [math]::Floor($Seconds))
    $d = [math]::Floor($s / 86400)
    $h = [math]::Floor(($s % 86400) / 3600)
    $m = [math]::Floor(($s % 3600) / 60)
    if ($d -gt 0) { return "${d}d ${h}h" }
    if ($h -gt 0) { return "${h}h ${m}m" }
    if ($m -gt 0) { return "${m}m" }
    return '<1m'
}

# A clock time, with the weekday when it isn't today: "16:40", "Mon 09:00"
function Format-When($Ts, [double]$Now) {
    if ($null -eq $Ts) { return '?' }
    $t = ConvertFrom-Epoch $Ts
    if ($t.Date -eq (ConvertFrom-Epoch $Now).Date) { return $t.ToString('HH:mm') }
    return $t.ToString('ddd HH:mm')
}

function Format-Ago($Ts, [double]$Now) {
    if ($null -eq $Ts) { return '' }
    if ($Now - [double]$Ts -lt 60) { return 'just now' }
    return (Format-Duration ($Now - [double]$Ts)) + ' ago'
}

function Format-Percent($P) {
    "$(Round-Half-Up $P)%"
}

# "812k", "1M", "1.5M"
function Format-Tokens($N) {
    if ($null -eq $N) { return '?' }
    $n = [double]$N
    if ($n -ge 1e6) {
        $m = $n / 1e6
        if ($m -ge 10 -or [math]::Abs($m - [math]::Round($m)) -lt 0.05) { return "$(Round-Half-Up $m)M" }
        return $m.ToString('0.0', [Globalization.CultureInfo]::InvariantCulture) + 'M'
    }
    if ($n -ge 1e3) { return "$(Round-Half-Up ($n / 1e3))k" }
    return "$(Round-Half-Up $n)"
}

# The window has reset since the reading was taken: its usage is unknown until the next Claude
# Code response, so it is shown as reset, never as a made-up 0%.
function Test-Reset($Limit, [double]$Now) {
    if ($null -eq $Limit) { return $false }
    return [bool]$Limit.expired -or ($null -ne $Limit.resets_at -and [double]$Limit.resets_at -le $Now)
}

# "none" | "normal" | "warn" | "critical"
function Get-Level($Percent) {
    if ($null -eq $Percent) { return 'none' }
    if ([double]$Percent -ge $CriticalAt) { return 'critical' }
    if ([double]$Percent -ge $WarnAt) { return 'warn' }
    return 'normal'
}

function Format-Limit([string]$Name, $Limit, [double]$Now) {
    if ($null -eq $Limit) { return "${Name}: no reading yet" }
    if (Test-Reset $Limit $Now) { return "${Name}: reset at $(Format-When $Limit.resets_at $Now)${Dot}no reading since" }
    $parts = @("${Name}: $(Format-Percent $Limit.used_percentage)")
    if ($null -ne $Limit.resets_at) {
        $parts += "resets $(Format-When $Limit.resets_at $Now)${Dot}in $(Format-Duration ([double]$Limit.resets_at - $Now))"
    }
    $parts += "as of $(Format-When $Limit.as_of $Now)"
    return $parts -join $Dot
}

# For the tooltip: "5h 34% (2h 13m)", "7d reset", or '' without a reading. Either window can be
# missing while the other is there.
function Format-Short([string]$Name, $Limit, [double]$Now) {
    if ($null -eq $Limit) { return '' }
    if (Test-Reset $Limit $Now) { return "$Name reset" }
    $text = "$Name $(Format-Percent $Limit.used_percentage)"
    if ($null -ne $Limit.resets_at) { $text += " ($(Format-Duration ([double]$Limit.resets_at - $Now)))" }
    return $text
}

function Format-Session($S, [double]$Now) {
    $ctx = $S.context
    $parts = @($S.title)
    $model = $S.model_short
    if (-not $model) { $model = $S.model }
    if ($model) { $parts += $model }
    if ($null -ne $ctx -and $null -ne $ctx.used_percentage) {
        $parts += "$(Format-Percent $ctx.used_percentage) used"
        $parts += "$(Format-Tokens $ctx.free_tokens) free of $(Format-Tokens $ctx.size)"
    } else {
        $parts += 'context not measured yet'
    }
    if ($S.state -eq 'ended') { $parts += "ended $(Format-Ago $S.ended_at $Now)" }
    elseif ($S.state -eq 'idle') { $parts += "idle $(Format-Ago $S.last_response_at $Now)" }
    else { $parts += Format-Ago $S.last_response_at $Now }
    return $parts -join $Dot
}

function Format-SessionTip($S) {
    $parts = @()
    if ($S.cwd_display) { $parts += $S.cwd_display }
    if ($S.cost_usd) { $parts += "$About `$" + ([double]$S.cost_usd).ToString('0.00', [Globalization.CultureInfo]::InvariantCulture) }
    return $parts -join $Dot
}

# Everything the tray shows, from one report: @{ Badge; Level; Tooltip; Items = @(@{ Text; Tip } or '-') }
function Get-View($Report, [string]$ErrorText, $CodexReport, [string]$CodexError, $Settings, [double]$Now) {
    $limits = $null
    if ($null -ne $Report) { $limits = $Report.limits }
    $five = $null
    $seven = $null
    $spend = $null
    if ($null -ne $limits) { $five = $limits.five_hour; $seven = $limits.seven_day; $spend = $limits.spend_limit }
    # The weekly limit of one model, from claude-usage 0.6.0 on. An older report has no such property.
    $fable = $null
    if ($null -ne $limits -and $null -ne $limits.PSObject.Properties['fable']) { $fable = $limits.fable }

    $codexLimits = $null
    if ($null -ne $CodexReport) { $codexLimits = $CodexReport.limits }
    $codexFive = $null; $codexSeven = $null
    if ($null -ne $codexLimits) { $codexFive = $codexLimits.five_hour; $codexSeven = $codexLimits.seven_day }
    $selected = $Settings.IconSource
    $selectedEnabled = if ($selected -eq 'codex') { $Settings.ShowCodex } else { $Settings.ShowClaude }
    $selectedFive = if ($selected -eq 'codex') { $codexFive } else { $five }
    $selectedSeven = if ($selected -eq 'codex') { $codexSeven } else { $seven }
    $selectedError = if ($selected -eq 'codex') { $CodexError } else { $ErrorText }
    $stale = $selected -eq 'codex' -and $null -ne $CodexReport -and [bool]$CodexError

    if (-not $selectedEnabled) {
        $badge = $Dash; $level = 'none'
    } elseif ($stale) {
        $badge = if ($null -ne $selectedFive -and -not (Test-Reset $selectedFive $Now)) { [string](Round-Half-Up $selectedFive.used_percentage) } else { $Dash }
        $level = 'none'
    } elseif ($selectedError -and $selected -eq 'claude') {
        $badge = '!'; $level = 'critical'
    } elseif ($null -eq $selectedFive -or (Test-Reset $selectedFive $Now)) {
        $badge = $Dash; $level = 'none'
    } else {
        $badge = [string](Round-Half-Up $selectedFive.used_percentage)
        $level = Get-Level $selectedFive.used_percentage
    }
    $name = if ($selected -eq 'codex') { 'Codex' } else { 'Claude' }
    $parts = @((Format-Short '5h' $selectedFive $Now), (Format-Short '7d' $selectedSeven $Now)) | Where-Object { $_ }
    if (-not $selectedEnabled) { $tooltip = "$name disabled; open the menu" }
    elseif ($stale) { $tooltip = "$name stale: " + (@($parts) -join $Dot) }
    elseif ($selectedError) { $tooltip = "${name}: $selectedError" }
    elseif (@($parts).Count -eq 0) { $tooltip = "${name}: no reading yet" }
    else { $tooltip = $name + ' ' + (@($parts) -join $Dot) }

    $items = @()
    if ($Settings.ShowClaude) {
        $items += @{ Text = 'Claude Code plan limits'; Tip = '' }
        if ($ErrorText) { $items += @{ Text = "Claude: $ErrorText"; Tip = '' } }
        $items += @{ Text = (Format-Limit '5 hours' $five $Now); Tip = '' }
        $items += @{ Text = (Format-Limit '7 days' $seven $Now); Tip = '' }
        if ($null -ne $spend) { $items += @{ Text = (Format-Limit 'Spend limit' $spend $Now); Tip = '' } }
        if ($null -ne $fable) { $items += @{ Text = (Format-Limit 'Fable, 7 days' $fable $Now); Tip = '' } }
        $items += '-'
    }
    if ($Settings.ShowCodex -and ($null -ne $CodexReport -or $selected -eq 'codex')) {
        $items += @{ Text = 'Codex plan limits'; Tip = '' }
        if ($CodexError) { $items += @{ Text = "Codex: $CodexError"; Tip = '' } }
        foreach ($line in @((Format-Limit '5 hours' $codexFive $Now), (Format-Limit '7 days' $codexSeven $Now))) {
            $items += @{ Text = $(if ($CodexError -and $null -ne $CodexReport) { "stale${Dot}$line" } else { $line });
                         Tip = ''; Stale = [bool]($CodexError -and $null -ne $CodexReport) }
        }
        $items += '-'
    }
    if ($Settings.ShowClaude) {
        $items += @{ Text = 'Claude Code sessions'; Tip = '' }
        $sessions = @()
        if ($null -ne $Report -and $null -ne $Report.sessions) { $sessions = @($Report.sessions) }
        if ($sessions.Count -eq 0) { $items += @{ Text = 'No Claude Code session seen in the last 24 hours'; Tip = '' } }
        foreach ($s in $sessions) { $items += @{ Text = (Format-Session $s $Now); Tip = (Format-SessionTip $s) } }
    }
    if (-not $Settings.ShowClaude -and -not $Settings.ShowCodex) { $items += @{ Text = 'No service enabled'; Tip = '' } }

    # NotifyIcon.Text takes at most 63 characters on .NET Framework.
    if ($tooltip.Length -gt 63) { $tooltip = $tooltip.Substring(0, 63) }
    return @{ Badge = $badge; Level = $level; Tooltip = $tooltip; Items = $items; IconSource = $selected }
}

if ($Print) {
    $now = Get-Now
    $result = if ($settings.ShowClaude) { Get-Report } else { @{ Report = $null; Error = '' } }
    $codex = if ($settings.ShowCodex) { Get-CodexReport } else { @{ Report = $null; Error = '' } }
    $view = Get-View $result.Report $result.Error $codex.Report $codex.Error $settings $now
    "icon:    $($view.Badge) ($($view.Level))"
    "tooltip: $($view.Tooltip)"
    foreach ($item in $view.Items) {
        if ($item -eq '-') { '---' }
        elseif ($item.Tip) { "$($item.Text)    [$($item.Tip)]" }
        else { $item.Text }
    }
    exit 0
}

# --- the tray icon -----------------------------------------------------------------------------

# One icon, however often the script is started (a Startup shortcut plus a manual start).
$mutex = New-Object System.Threading.Mutex($false, 'Local\ClaudeUsageTray')
if (-not $mutex.WaitOne(0)) { exit 0 }

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace ClaudeUsage -Name Native -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool DestroyIcon(System.IntPtr handle);
'@
[System.Windows.Forms.Application]::EnableVisualStyles()

# The percentage on a coloured square (Claude) or circle (Codex).
function New-BadgeIcon([string]$Text, [string]$Level, [string]$Source) {
    $size = [System.Windows.Forms.SystemInformation]::SmallIconSize
    $bmp = New-Object System.Drawing.Bitmap $size.Width, $size.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    switch ($Level) {
        'critical' { $color = [System.Drawing.Color]::FromArgb(218, 68, 83) }
        'warn'     { $color = [System.Drawing.Color]::FromArgb(246, 116, 0) }
        'normal'   { $color = [System.Drawing.Color]::FromArgb(39, 128, 190) }
        default    { $color = [System.Drawing.Color]::FromArgb(110, 110, 110) }
    }
    $brush = New-Object System.Drawing.SolidBrush $color
    if ($Source -eq 'codex') { $g.FillEllipse($brush, 0, 0, $size.Width, $size.Height) }
    else { $g.FillRectangle($brush, 0, 0, $size.Width, $size.Height) }
    $px = $size.Height * 0.62
    if ($Text.Length -ge 3) { $px = $size.Height * 0.46 }
    $font = New-Object System.Drawing.Font('Segoe UI', [single]$px, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $format = New-Object System.Drawing.StringFormat
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $rect = New-Object System.Drawing.RectangleF(0, 0, $size.Width, $size.Height)
    $g.DrawString($Text, $font, [System.Drawing.Brushes]::White, $rect, $format)
    $g.Dispose(); $font.Dispose(); $brush.Dispose(); $format.Dispose()
    # FromHandle doesn't own the handle: keep a copy that does, and free the original.
    $handle = $bmp.GetHicon()
    $icon = [System.Drawing.Icon]::FromHandle($handle).Clone()
    [void][ClaudeUsage.Native]::DestroyIcon($handle)
    $bmp.Dispose()
    return $icon
}

$notify = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$menu.ShowItemToolTips = $true
$notify.ContextMenuStrip = $menu
$script:codexLast = $null
$script:codexError = ''
$script:lastCodexPoll = 0

function Update-Tray {
    try {
        $now = Get-Now
        $result = if ($settings.ShowClaude) { Get-Report } else { @{ Report = $null; Error = '' } }
        if ($settings.ShowCodex -and ($now - $script:lastCodexPoll -ge 120)) {
            $script:lastCodexPoll = $now
            $codex = Get-CodexReport
            if ($null -ne $codex.Report) { $script:codexLast = $codex.Report }
            $script:codexError = $codex.Error
        }
        $view = Get-View $result.Report $result.Error $script:codexLast $script:codexError $settings $now
    } catch {
        $view = Get-View $null "$($_.Exception.Message)" $script:codexLast $script:codexError $settings (Get-Now)
    }
    $old = $notify.Icon
    $notify.Icon = New-BadgeIcon $view.Badge $view.Level $view.IconSource
    if ($null -ne $old) { $old.Dispose() }
    $notify.Text = $view.Tooltip

    $menu.Items.Clear()
    foreach ($item in $view.Items) {
        if ($item -eq '-') { [void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator)); continue }
        $entry = New-Object System.Windows.Forms.ToolStripMenuItem($item.Text)
        if ($item.Tip) { $entry.ToolTipText = $item.Tip }
        if ($item.Stale) { $entry.ForeColor = [System.Drawing.Color]::Gray }
        [void]$menu.Items.Add($entry)
    }
    [void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
    $claudeToggle = New-Object System.Windows.Forms.ToolStripMenuItem('Show Claude Code')
    $claudeToggle.Checked = $settings.ShowClaude
    $claudeToggle.add_Click({
        $script:settings.ShowClaude = -not $script:settings.ShowClaude
        Save-Settings
        Update-Tray
    })
    [void]$menu.Items.Add($claudeToggle)
    $codexToggle = New-Object System.Windows.Forms.ToolStripMenuItem('Show Codex')
    $codexToggle.Checked = $settings.ShowCodex
    $codexToggle.add_Click({
        $script:settings.ShowCodex = -not $script:settings.ShowCodex
        $script:lastCodexPoll = 0
        Save-Settings
        Update-Tray
    })
    [void]$menu.Items.Add($codexToggle)
    $sourceMenu = New-Object System.Windows.Forms.ToolStripMenuItem('Icon shows')
    foreach ($choice in @('claude', 'codex')) {
        $label = if ($choice -eq 'claude') { 'Claude' } else { 'Codex' }
        $entry = New-Object System.Windows.Forms.ToolStripMenuItem($label)
        $entry.Tag = $choice
        $entry.Checked = $settings.IconSource -eq $choice
        $entry.add_Click({
            param($sender, $e)
            $script:settings.IconSource = [string]$sender.Tag
            Save-Settings
            Update-Tray
        })
        [void]$sourceMenu.DropDownItems.Add($entry)
    }
    [void]$menu.Items.Add($sourceMenu)
    $testClaude = New-Object System.Windows.Forms.ToolStripMenuItem('Test Claude availability')
    $testClaude.add_Click({
        $check = Get-Report
        $message = if ($check.Error) { $check.Error }
                   elseif ($null -ne $check.Report.limits.five_hour) { 'Ready' }
                   else { 'Helper ready; limits appear after a Claude Code response' }
        [void][System.Windows.Forms.MessageBox]::Show($message, 'Claude availability')
    })
    [void]$menu.Items.Add($testClaude)
    $testCodex = New-Object System.Windows.Forms.ToolStripMenuItem('Test Codex availability')
    $testCodex.add_Click({
        $check = Get-CodexReport
        $message = if ($check.Error) { $check.Error } else { 'Signed in; Codex limits are ready' }
        [void][System.Windows.Forms.MessageBox]::Show($message, 'Codex availability')
    })
    [void]$menu.Items.Add($testCodex)
    [void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
    $refresh = New-Object System.Windows.Forms.ToolStripMenuItem('Refresh')
    $refresh.add_Click({ $script:lastCodexPoll = 0; Update-Tray })
    [void]$menu.Items.Add($refresh)
    $quit = New-Object System.Windows.Forms.ToolStripMenuItem('Quit')
    $quit.add_Click({
        $timer.Stop()
        $notify.Visible = $false
        [System.Windows.Forms.Application]::Exit()
    })
    [void]$menu.Items.Add($quit)
}

# A left click opens the same menu as a right click. NotifyIcon only does that for the right
# button, through a private method.
$notify.add_MouseUp({
    param($sender, $e)
    if ($e.Button -eq [System.Windows.Forms.MouseButtons]::Left) {
        $show = [System.Windows.Forms.NotifyIcon].GetMethod('ShowContextMenu',
            [System.Reflection.BindingFlags]'Instance,NonPublic')
        [void]$show.Invoke($notify, $null)
    }
})

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = [math]::Max(5, $PollSeconds) * 1000
$timer.add_Tick({ Update-Tray })

Update-Tray
$notify.Visible = $true
$timer.Start()
[System.Windows.Forms.Application]::Run()

$notify.Dispose()
$mutex.ReleaseMutex()

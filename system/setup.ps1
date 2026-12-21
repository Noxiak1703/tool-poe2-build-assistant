# Sets up the PoE2 Build Assistant on Windows. Run it again at any time to update Path of Building.
#
#   setup.cmd                      everything with defaults
#   setup.cmd -Model kimi-k3       a different OpenCode Go model (tool calling required)
#   setup.cmd -Autostart           start the assistant automatically when you log in
#   setup.cmd -PobDev              use Path of Building's development branch (newest fixes, not yet released)
#
# What it does, all inside this folder unless noted:
#   1. Python: an embedded Python 3.12 in .\python (no system-wide install)
#   2. Path of Building (PoE2): the latest release in .\pob (your login and builds there are kept on updates)
#   3. config.toml with these paths, if there is none yet
# The chat model runs on OpenCode Go (cloud, needs your API key from the Settings view);
# nothing model-sized is installed or downloaded here.
param(
    [string]$Model = "",
    [string]$Language = "",
    [switch]$SkipPoB,
    [switch]$PobDev,
    [switch]$Autostart
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is many times faster without the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path $PSScriptRoot -Parent   # the user folder; this script lives in system\
$PythonVersion = "3.12.8"
$PobRepo = "PathOfBuildingCommunity/PathOfBuilding-PoE2"
$UserAgent = "poe2-build-assistant-setup"

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
# Runs a program; Windows PowerShell 5 would treat its progress output on stderr as an error
function Run-Native([string]$exe, [string[]]$arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $exe @arguments 2>&1 | ForEach-Object { "$_" } | Out-Host } finally { $ErrorActionPreference = $old }
    return $LASTEXITCODE
}
function Info($text) { Write-Host "   $text" }

# ---------- 1. Python ----------
Step "Python"
$Python = Join-Path $Root "python\python.exe"
if (Test-Path $Python) {
    Info "Embedded Python is already there."
} else {
    $zip = Join-Path $env:TEMP "python-$PythonVersion-embed-amd64.zip"
    Info "Downloading Python $PythonVersion (embedded, about 11 MB) ..."
    Invoke-WebRequest -UseBasicParsing -UserAgent $UserAgent -Uri "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $zip
    Expand-Archive -Path $zip -DestinationPath (Join-Path $Root "python") -Force
    Remove-Item $zip
    # The embedded Python ignores PYTHONPATH: its ._pth file lists the folders it imports from
    $pth = Get-ChildItem (Join-Path $Root "python") -Filter "python*._pth" | Select-Object -First 1
    Add-Content -Path $pth.FullName -Value "..\system\src" -Encoding ascii
    Info "Installed in .\python"
}
& $Python -c "import sys, tomllib, ssl, ctypes; print('   Python', sys.version.split()[0], 'ok')"

# ---------- 2. Path of Building ----------
Step "Path of Building (PoE2)"
$Pob = Join-Path $Root "pob"
if ($SkipPoB) {
    Info "Skipped (-SkipPoB)."
} else {
    if ($PobDev) {
        # Development branch: newest fixes, not yet in a release; the version is the commit
        $commit = Invoke-RestMethod -UseBasicParsing -UserAgent $UserAgent -Uri "https://api.github.com/repos/$PobRepo/commits/dev"
        $tag = "dev-" + $commit.sha.Substring(0, 9)
        $archive = "https://codeload.github.com/$PobRepo/zip/" + $commit.sha
    } else {
        $release = Invoke-RestMethod -UseBasicParsing -UserAgent $UserAgent -Uri "https://api.github.com/repos/$PobRepo/releases/latest"
        $tag = $release.tag_name
        $archive = "https://codeload.github.com/$PobRepo/zip/refs/tags/$tag"
    }
    $versionFile = Join-Path $Pob ".version"
    $current = if (Test-Path $versionFile) { (Get-Content $versionFile -Raw).Trim() } else { "" }
    if ($current -eq $tag) {
        Info "Path of Building $tag is up to date."
    } else {
        Info "Downloading Path of Building $tag (source release, a few hundred MB) ..."
        $zip = Join-Path $env:TEMP "pob-poe2-$tag.zip"
        Invoke-WebRequest -UseBasicParsing -UserAgent $UserAgent -Uri $archive -OutFile $zip
        $tmp = Join-Path $env:TEMP ("pob-poe2-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tmp | Out-Null
        Info "Unpacking ..."
        # Windows' own tar is much faster than Expand-Archive for many files. Named with its full path: from Git Bash,
        # "tar" is GNU tar, which reads "C:" as a remote host
        $tar = Join-Path $env:SystemRoot "System32\tar.exe"
        if (Test-Path $tar) {
            if ((Run-Native $tar @("-xf", $zip, "-C", $tmp)) -ne 0) { throw "Unpacking Path of Building failed." }
        } else {
            Expand-Archive -Path $zip -DestinationPath $tmp -Force
        }
        $unpacked = Get-ChildItem $tmp -Directory | Select-Object -First 1
        # Keep the PoB login (Settings.xml) and saved builds of an earlier version
        if (Test-Path $Pob) {
            foreach ($keep in @("src\Settings.xml", "src\Builds")) {
                $old = Join-Path $Pob $keep
                if (Test-Path $old) { Copy-Item $old (Join-Path $unpacked.FullName $keep) -Recurse -Force }
            }
            Remove-Item $Pob -Recurse -Force
        }
        Move-Item $unpacked.FullName $Pob
        Set-Content -Path $versionFile -Value $tag -Encoding ascii
        Remove-Item $tmp -Recurse -Force
        Remove-Item $zip
        Info "Installed in .\pob"
    }
}

# ---------- 3. config.toml ----------
Step "Settings"
$config = Join-Path $Root "config.toml"
if (Test-Path $config) {
    Info "config.toml exists and is left as it is."
} else {
    if (-not $Model) { $Model = "deepseek-v4.1-flash" }
    if (-not $Language) { $Language = switch ((Get-Culture).TwoLetterISOLanguageName) { "de" { "German" } "pl" { "Polish" } default { "English" } } }
    @"
# Written by setup.ps1. See system\config.example.toml for all options.

[pob]
path = "pob"

[opencode]
model = "$Model"

[characters]
dir = "characters"

[assistant]
language = "$Language"
"@ | ForEach-Object { [IO.File]::WriteAllText($config, $_, (New-Object Text.UTF8Encoding($false))) }  # no BOM: TOML readers reject it
    Info "config.toml written (model $Model, language $Language)."
}

# ---------- 4. Autostart (optional) ----------
if ($Autostart) {
    Step "Autostart"
    $pythonw = Join-Path $Root "python\pythonw.exe"
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument "-m poe2_assistant --serve" -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName "PoE2 Build Assistant" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Info "Task 'PoE2 Build Assistant' starts the assistant when you log in."
}

# ---------- Done ----------
Step "Done"
Info "1. Log in once in Path of Building so the assistant can import your characters:"
Info "   start pob\runtime\Path{space}of{space}Building-PoE2.exe, open the Import tab and log in."
Info "2. Start the assistant with start.cmd (opens http://127.0.0.1:8766)."
Info "3. Press + next to the character list and import your character by its name in game."
Info "4. In the Settings view, enter your OpenCode API key and pick the chat model (stored encrypted on this PC)."

param([int]$WaitPid=0,[string]$RequestedTag='')
# 052: optional stable release check before the existing launcher.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$root=$PSScriptRoot
$tool=Join-Path $root 'thicc_tool'
$py=Join-Path $tool '.venv\Scripts\python.exe'
$manager=Join-Path $root 'update_manager.py'
$releases='https://github.com/sshazoxt/Wuwa-Thicc-Tool/releases'
function Notice([string]$text) { [void][Windows.Forms.MessageBox]::Show($text,'Thicc Tool — Updates','OK','Information') }
function Guard {
    $folder=Join-Path $root '.updates'
    if (Test-Path -LiteralPath $folder) {
        if ((Get-Item -LiteralPath $folder -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe update directory.' }
        foreach ($j in @(Get-ChildItem -LiteralPath $folder -Directory -Filter 'backup-*')) {
            $journal=Join-Path $j.FullName 'journal.json'
            if (Test-Path -LiteralPath $journal) {
                if ($j.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe update backup.' }
                $data=Get-Content -LiteralPath $journal -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($data.state -eq 'installing') { throw "An update was interrupted. Recover the backup before launching: $($j.FullName)" }
            }
        }
        if (Test-Path -LiteralPath (Join-Path $folder 'install.lock')) { throw 'An update is active or was interrupted. Check .updates before launching.' }
    }
}
try {
    if ($WaitPid -gt 0) {
        $p=Get-Process -Id $WaitPid -ErrorAction SilentlyContinue
        if ($p -and !$p.WaitForExit(30000)) { Notice 'Close the running Thicc Tool before updating.'; exit 1 }
    }
    Guard
} catch { Notice $_.Exception.Message; exit 1 }
try {
    $local=(Get-Content -LiteralPath (Join-Path $root 'VERSION') -Raw).Trim()
    [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
    $r=Invoke-RestMethod -Uri 'https://api.github.com/repos/sshazoxt/Wuwa-Thicc-Tool/releases/latest' -Headers @{'User-Agent'='Thicc-Tool-Updater/052';'Accept'='application/vnd.github+json'} -TimeoutSec 6
    $tag=[string]$r.tag_name
    if (!$r.draft -and !$r.prerelease -and $tag -match '^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$') {
        $latest=$tag.TrimStart('v')
        if ([version]$latest -gt [version]$local) {
            if ($RequestedTag -and $RequestedTag -ne $tag) { Notice 'The latest release changed since the previous check. Review the new version.' }
            $name="Thicc_Tool-v$latest.zip"
            $asset=@($r.assets | Where-Object { $_.name -eq $name })
            $checksum=@($r.assets | Where-Object { $_.name -eq ($name+'.sha256') })
            $canInstall=($asset.Count -eq 1 -and ($asset[0].digest -match '^sha256:[0-9a-fA-F]{64}$' -or $checksum.Count -eq 1) -and (Test-Path -LiteralPath $py) -and !(Test-Path -LiteralPath (Join-Path $root '.git')))
            if ($canInstall) {
                $prompt="Installed: $local`nAvailable: $latest`n`nDownload and install this stable release now?`nExisting files will be backed up. Your cache, mods and saved settings will be preserved.`n`nNo = Continue with the installed version."
                if ([Windows.Forms.MessageBox]::Show($prompt,'Thicc Tool — Update available','YesNo','Question') -eq [Windows.Forms.DialogResult]::Yes) {
                    $lock=$null
                    try {
                        $lock=[IO.File]::Open((Join-Path $tool '.thicc_environment.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
                        # Fail closed if the running-process query cannot be made.
                        $active=@(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
                            ($_.CommandLine -and $_.CommandLine.IndexOf($tool,[StringComparison]::OrdinalIgnoreCase) -ge 0) -or
                            ($_.ExecutablePath -and $_.ExecutablePath.StartsWith((Join-Path $tool '.venv')+'\',[StringComparison]::OrdinalIgnoreCase))
                        })
                        if ($active.Count -gt 0) { throw 'Close all Thicc Tool instances before installing an update.' }
                        $progress=New-Object Windows.Forms.Form
                        $progress.Text='Thicc Tool — Updating'; $progress.StartPosition='CenterScreen'; $progress.ClientSize=New-Object Drawing.Size(460,90); $progress.ControlBox=$false
                        $label=New-Object Windows.Forms.Label; $label.Text='Downloading, verifying and installing release...'; $label.SetBounds(12,12,436,24); $progress.Controls.Add($label)
                        $bar=New-Object Windows.Forms.ProgressBar; $bar.Style='Marquee'; $bar.SetBounds(12,46,436,16); $progress.Controls.Add($bar)
                        $out=[IO.Path]::GetTempFileName(); $err=[IO.Path]::GetTempFileName()
                        try {
                            $progress.Show(); [Windows.Forms.Application]::DoEvents()
                            $argsLine='"'+$manager+'" --install '+$tag
                            $proc=Start-Process -FilePath $py -ArgumentList $argsLine -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
                            try { $null=$proc.Handle } catch { }
                            while (!$proc.HasExited) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 100; $proc.Refresh() }
                            $proc.WaitForExit()
                            $details=(Get-Content -LiteralPath $out -Raw -ErrorAction SilentlyContinue)+"`n"+(Get-Content -LiteralPath $err -Raw -ErrorAction SilentlyContinue)
                            if ($proc.ExitCode -ne 0) { throw $details }
                            Notice ("Update completed. Starting Thicc Tool.`n"+$details)
                        } finally { $progress.Close(); $progress.Dispose(); Remove-Item -LiteralPath $out,$err -Force -ErrorAction SilentlyContinue }
                    } catch { Notice ('Update not completed: '+$_.Exception.Message) }
                    finally { if ($lock) { $lock.Dispose() } }
                }
            } else {
                $reason='Automatic installation requires a verified release ZIP and an initialized Python environment.'
                if (Test-Path -LiteralPath (Join-Path $root '.git')) { $reason='This is a Git development checkout. Use Git to update without overwriting local changes.' }
                if ([Windows.Forms.MessageBox]::Show("Installed: $local`nAvailable: $latest`n`n$reason`n`nOpen the official release page?",'Thicc Tool — Update available','YesNo','Information') -eq [Windows.Forms.DialogResult]::Yes) { Start-Process ($releases+'/tag/'+$tag) }
            }
        } elseif ($RequestedTag) { Notice 'No newer stable release is currently available.' }
    }
} catch {
    # Network unavailable, API limit or no releases: never block normal launch.
    if ($RequestedTag) { Notice ('Could not check for updates: '+$_.Exception.Message) }
}
try { Guard } catch { Notice $_.Exception.Message; exit 1 }
& (Join-Path $tool 'launcher.ps1')

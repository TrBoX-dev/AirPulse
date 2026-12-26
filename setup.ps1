param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $extra = if ($Uninstall) { ' -Uninstall' } else { '' }
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"$extra"
    exit
}
Set-Location $env:TEMP
$apps = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
$dir = "$env:ProgramFiles\AirPulse"
$rule = 'AirPulse - block LibreHardwareMonitor web from network'
$links = @("$([Environment]::GetFolderPath('Desktop'))\AirPulse.lnk", "$([Environment]::GetFolderPath('Programs'))\AirPulse.lnk")

function Stop-Everything {
    foreach ($name in 'MusicBar', 'MusicBar-Sensors', 'AirPulse', 'AirPulse-Sensors', 'AirPulse-Heal') {
        Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    }
    Get-Process LibreHardwareMonitor -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
        Where-Object { $_.CommandLine -match 'music_bar\.py|MusicBar\\app\.pyw|AirPulse\\' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
}

function Remove-Version($base, $title) {
    foreach ($name in $base, "$base-Sensors", "$base-Heal") {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    }
    Remove-Item "$apps\$base" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-NetFirewallRule -DisplayName "$base - block LibreHardwareMonitor web from network" -ErrorAction SilentlyContinue
    Remove-Item "$([Environment]::GetFolderPath('Desktop'))\$title.lnk", "$([Environment]::GetFolderPath('Programs'))\$title.lnk" -ErrorAction SilentlyContinue
    if (Test-Path "$env:ProgramFiles\$base") { Remove-Item "$env:ProgramFiles\$base" -Recurse -Force }
}

try {
    Stop-Everything
    Remove-Version 'MusicBar' 'Music Bar'
    if ($Uninstall) {
        Remove-Version 'AirPulse' 'AirPulse'
        Write-Host 'Removed.' -ForegroundColor Green
    }
    else {
        Write-Host '1/5 Python libraries...'
        $python = (& python -c "import sys; print(sys.executable)").Trim()
        & $python -m pip install --quiet hidapi pycaw psutil winrt-runtime winrt-Windows.Foundation winrt-Windows.Foundation.Collections winrt-Windows.Globalization winrt-Windows.Graphics.Imaging winrt-Windows.Media.Ocr winrt-Windows.Storage.Streams
        if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
        $pythonw = Join-Path (Split-Path $python) 'pythonw.exe'

        Write-Host '2/5 PawnIO driver (for CPU temperature)...'
        winget install --id namazso.PawnIO -e --accept-source-agreements --accept-package-agreements

        Write-Host '3/5 LibreHardwareMonitor...'
        New-Item -ItemType Directory -Force "$dir\lhm" | Out-Null
        $zip = "$env:TEMP\lhm.zip"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip' -OutFile $zip -UseBasicParsing
        Unblock-File $zip
        Expand-Archive $zip "$dir\lhm" -Force
        Remove-Item $zip
        @'
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <appSettings>
    <add key="startMinMenuItem" value="true" />
    <add key="minTrayMenuItem" value="true" />
    <add key="minCloseMenuItem" value="true" />
    <add key="runWebServerMenuItem" value="true" />
    <add key="listenerPort" value="8085" />
    <add key="cpuMenuItem" value="true" />
    <add key="mainboardMenuItem" value="false" />
    <add key="gpuMenuItem" value="false" />
    <add key="ramMenuItem" value="false" />
    <add key="hddMenuItem" value="false" />
    <add key="nicMenuItem" value="false" />
    <add key="fanControllerMenuItem" value="false" />
    <add key="psuMenuItem" value="false" />
    <add key="batteryMenuItem" value="false" />
  </appSettings>
</configuration>
'@ | Set-Content "$dir\lhm\LibreHardwareMonitor.config" -Encoding UTF8

        # The web server has no password, so other devices must not reach it.
        Remove-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue
        New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort 8085 -Action Block | Out-Null

        Write-Host '4/5 Automatic start...'
        foreach ($file in 'common.py', 'power.py', 'download.py', 'ocr.py', 'restart.ps1', 'tray.py', 'engine.pyw', 'app.pyw', 'airpulse.ico', 'setup.ps1') {
            Copy-Item "$PSScriptRoot\$file" $dir -Force
        }
        # Entry for Installed apps and Revo Uninstaller.
        $key = "$apps\AirPulse"
        New-Item $key -Force | Out-Null
        $info = @{ DisplayName = 'AirPulse'; DisplayVersion = '1.0'; Publisher = 'AirPulse'
            DisplayIcon = "$dir\airpulse.ico"; InstallLocation = $dir
            UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dir\setup.ps1`" -Uninstall" }
        foreach ($name in $info.Keys) { Set-ItemProperty $key -Name $name -Value $info[$name] }
        foreach ($name in 'NoModify', 'NoRepair') { Set-ItemProperty $key -Name $name -Value 1 -Type DWord }
        $shell = New-Object -ComObject WScript.Shell
        foreach ($path in $links) {
            $link = $shell.CreateShortcut($path)
            $link.TargetPath = $pythonw
            $link.Arguments = "`"$dir\app.pyw`""
            $link.WorkingDirectory = $dir
            $link.IconLocation = "$dir\airpulse.ico"
            $link.Save()
        }
        $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)

        $action = New-ScheduledTaskAction -Execute "$dir\lhm\LibreHardwareMonitor.exe" -WorkingDirectory "$dir\lhm"
        $who = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
        Register-ScheduledTask -TaskName 'AirPulse-Sensors' -Action $action -Trigger $trigger -Principal $who -Settings $settings -Force | Out-Null

        $action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$dir\engine.pyw`" --logon" -WorkingDirectory $dir
        $who = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName 'AirPulse' -Action $action -Trigger $trigger -Principal $who -Settings $settings -Force | Out-Null

        # On-demand task that restarts the sensors without a permission prompt.
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$dir\restart.ps1`""
        $who = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
        Register-ScheduledTask -TaskName 'AirPulse-Heal' -Action $action -Principal $who -Settings $settings -Force | Out-Null
        $service = New-Object -ComObject Schedule.Service
        $service.Connect()
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $service.GetFolder('\').GetTask('AirPulse-Heal').SetSecurityDescriptor("D:(A;;FA;;;BA)(A;;FA;;;SY)(A;;GRGX;;;$sid)", 0)
        Write-Host '5/5 Starting...'
        Start-ScheduledTask -TaskName 'AirPulse-Sensors'
        Start-ScheduledTask -TaskName 'AirPulse'
        Start-Sleep -Seconds 15
        Write-Host ''
        Write-Host 'Last lines of the log:'
        Get-Content "$env:LOCALAPPDATA\AirPulse.log" -Tail 4
        Write-Host ''
        Write-Host 'Finished.' -ForegroundColor Green
    }
}
catch {
    Write-Host "ERROR: $_" -ForegroundColor Red
}
Read-Host 'Press Enter to close'

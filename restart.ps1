Stop-ScheduledTask -TaskName AirPulse-Sensors -ErrorAction SilentlyContinue
Get-Process LibreHardwareMonitor -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 3
Start-ScheduledTask -TaskName AirPulse-Sensors

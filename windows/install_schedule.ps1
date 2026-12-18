# Registers a Windows scheduled task that runs a scan every 2 hours, 7am-11pm, wakes the PC from sleep for it, and runs a catch-up scan 2 minutes after you log in.
# Runs only while you're logged in; catches up after the PC wakes.
$script = Join-Path $PSScriptRoot "run_scan.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At 7:00am
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 7:00am -RepetitionInterval (New-TimeSpan -Hours 2) -RepetitionDuration (New-TimeSpan -Hours 16)).Repetition
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = "PT2M"
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName "Arlington Rental Scan" -Action $action -Trigger @($trigger, $logon) -Settings $settings -Description "Scans Zillow and Craigslist for matching rentals and posts new ones to Discord" -Force
Write-Host "Scheduled. Run now with: Start-ScheduledTask -TaskName 'Arlington Rental Scan'"

# Registers two Windows scheduled tasks (both wake the PC from sleep):
#  - "Arlington Rental Scan": every 2 hours 7am-9pm, plus a catch-up scan 2 minutes after you log in. Posts only new matches.
#  - "Arlington Rental Scan End of Day": 11pm scan, then a Discord check-in with today's new matches (or "no new listings today").
# Runs only while you're logged in; catches up after the PC wakes.
$script = Join-Path $PSScriptRoot "run_scan.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At 7:00am
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 7:00am -RepetitionInterval (New-TimeSpan -Hours 2) -RepetitionDuration (New-TimeSpan -Hours 14 -Minutes 30)).Repetition
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = "PT2M"
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName "Arlington Rental Scan" -Action $action -Trigger @($trigger, $logon) -Settings $settings -Description "Scans Zillow and Craigslist for matching rentals and posts new ones to Discord" -Force
$eodAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -EndOfDay"
$eodTrigger = New-ScheduledTaskTrigger -Daily -At 11:00pm
Register-ScheduledTask -TaskName "Arlington Rental Scan End of Day" -Action $eodAction -Trigger $eodTrigger -Settings $settings -Description "11pm scan plus end-of-day Discord check-in" -Force
Write-Host "Scheduled. Run now with: Start-ScheduledTask -TaskName 'Arlington Rental Scan'"

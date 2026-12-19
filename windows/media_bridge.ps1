# Built-in Windows PowerShell fallback for the local Windows media session manager.
# JSON lines in/out; no external data or commands are executed.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $script:ManagerType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
    $script:PropertiesType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
    $script:AsTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    if (-not $script:AsTask) { throw 'Windows Runtime async bridge unavailable' }
    function Wait-WinRT($Operation, [Type]$ResultType) {
        $task = $script:AsTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
        if (-not $task.Wait(1800)) { throw 'Windows media operation timed out' }
        return $task.Result
    }
    $script:Manager = Wait-WinRT ($script:ManagerType::RequestAsync()) $script:ManagerType
    [Console]::WriteLine('{"ok":true,"ready":true}')
} catch {
    [Console]::WriteLine((@{ok=$false;error=$_.Exception.Message} | ConvertTo-Json -Compress))
    exit 1
}
while ($null -ne ($line=[Console]::ReadLine())) {
    try {
        $r=$line | ConvertFrom-Json
        $session=$script:Manager.GetCurrentSession()
        if (-not $session) {
            $sessions=@($script:Manager.GetSessions())
            $session=$sessions | Where-Object { [int]$_.GetPlaybackInfo().PlaybackStatus -eq 4 } | Select-Object -First 1
            if (-not $session) { $session=$sessions | Select-Object -First 1 }
        }
        if (-not $session) {
            if ($r.action -ne 'state') { throw 'No active Windows media session' }
            $out=@{ok=$true;media=@{title='Nothing playing';artist='Start media on your PC';playing=$false;duration=0;position=0;seek=$false}}
        } elseif ($r.action -eq 'state') {
            $p=$null
            try { $p=Wait-WinRT ($session.TryGetMediaPropertiesAsync()) $script:PropertiesType } catch {}
            $info=$session.GetPlaybackInfo()
            $timeline=$session.GetTimelineProperties()
            $playing=([int]$info.PlaybackStatus -eq 4)
            $duration=[Math]::Max(0,[int]$timeline.EndTime.TotalSeconds)
            $position=[Math]::Max(0,[int]$timeline.Position.TotalSeconds)
            if ($playing -and $duration -gt 0) {
                try {
                    $elapsed=([datetimeoffset]::UtcNow-[datetimeoffset]$timeline.LastUpdatedTime).TotalSeconds
                    $position=[Math]::Min($duration,$position+[Math]::Max(0,[int]$elapsed))
                } catch {}
            }
            $title=if($p -and $p.Title){$p.Title}else{'Media'}
            $artist=if($p -and $p.Artist){$p.Artist}else{$session.SourceAppUserModelId}
            $out=@{ok=$true;media=@{title=$title;artist=$artist;playing=$playing;duration=$duration;position=$position;seek=[bool]$info.Controls.IsPlaybackPositionEnabled}}
        } else {
            switch ($r.action) {
                'play' {
                    $playing=[int]$session.GetPlaybackInfo().PlaybackStatus -eq 4
                    if($playing){$direct=$session.TryPauseAsync()}else{$direct=$session.TryPlayAsync()}
                    $directOk=$false
                    try{$directOk=Wait-WinRT $direct ([bool])}catch{}
                    if($directOk){$op=$null}else{$op=$session.TryTogglePlayPauseAsync()}
                }
                'next' {$op=$session.TrySkipNextAsync()}
                'prev' {$op=$session.TrySkipPreviousAsync()}
                'seek' {
                    $position=[double]$r.position
                    if($position -lt 0 -or $position -gt 86400){throw 'Invalid position'}
                    $op=$session.TryChangePlaybackPositionAsync([long]($position*10000000))
                }
                default {throw 'Unsupported media command'}
            }
            if ($op -and -not (Wait-WinRT $op ([bool]))) {throw 'Player rejected the command'}
            $out=@{ok=$true}
        }
        [Console]::WriteLine(($out | ConvertTo-Json -Compress -Depth 6))
    } catch {
        [Console]::WriteLine((@{ok=$false;error=$_.Exception.Message} | ConvertTo-Json -Compress))
    }
}

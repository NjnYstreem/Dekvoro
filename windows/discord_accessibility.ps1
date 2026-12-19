# Targeted Windows UI Automation query. No foreground activation, no full button enumeration.
param([string]$Action)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    $labels=switch ($Action) {
        'Microphone' {@('Mute','Unmute','Mute microphone','Unmute microphone','Toggle Mute')}
        'Deafen' {@('Deafen','Undeafen','Toggle Deafen')}
        'Screen sharing' {@('Share Your Screen','Share Screen','Stop Sharing Screen','Stop Streaming','Screen Share')}
        'Disconnect' {@('Disconnect','Disconnect from Voice','Disconnect from Voice Channel')}
        default {throw 'Unsupported Discord action'}
    }
    $processes=Get-Process -Name Discord,DiscordCanary,DiscordPTB -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -ne 0}
    if(-not $processes){throw 'Discord desktop window is not open'}
    $conditions=New-Object 'System.Collections.Generic.List[System.Windows.Automation.Condition]'
    foreach($label in $labels){
        $conditions.Add([System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,$label,[System.Windows.Automation.PropertyConditionFlags]::IgnoreCase))
    }
    $anyName=[System.Windows.Automation.OrCondition]::new([System.Windows.Automation.Condition[]]$conditions.ToArray())
    $isButton=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button)
    $enabled=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::IsEnabledProperty,$true)
    $condition=[System.Windows.Automation.AndCondition]::new([System.Windows.Automation.Condition[]]@($anyName,$isButton,$enabled))
    $candidates=New-Object 'System.Collections.Generic.List[System.Windows.Automation.AutomationElement]'
    $cache=[System.Windows.Automation.CacheRequest]::new()
    $cache.Add([System.Windows.Automation.AutomationElement]::NameProperty)
    $cache.Add([System.Windows.Automation.AutomationElement]::IsOffscreenProperty)
    $cache.TreeScope=[System.Windows.Automation.TreeScope]::Element
    foreach($p in $processes){
        $window=[System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
        if(-not $window){continue}
        $context=$cache.Activate()
        try{$found=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)}
        finally{$context.Dispose()}
        foreach($button in $found){
            if(-not $button.Cached.IsOffscreen){$candidates.Add($button)}
            if($candidates.Count -gt 1){break}
        }
        if($candidates.Count -gt 1){break}
    }
    if($candidates.Count -ne 1){throw 'Discord did not expose a unique accessible voice button. Keep the Discord window open (not minimized); the Deck will not switch focus.'}
    $invoke=$null
    if(-not $candidates[0].TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)){throw 'Discord did not expose an invokable voice button'}
    $invoke.Invoke()
    [Console]::WriteLine('{"ok":true}')
} catch {
    [Console]::WriteLine((@{ok=$false;error=$_.Exception.Message}|ConvertTo-Json -Compress))
    exit 1
}

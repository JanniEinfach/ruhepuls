# Settings

Everything Ruhepuls can change, with the catch and the exact places. This page is made from the
program itself (`tools/make_docs.py`), so it cannot fall behind. What is offered on a PC depends on
its hardware, its state and the goal chosen by the user.

Every change is shown before it is made, the previous value is stored, and each change can be undone
on its own. See [risk and rollback](risk-and-rollback.md).

## Games

### Turn off background recording

*Safe, takes effect at once*

The Game Bar constantly records the last seconds while you play. That costs graphics and memory performance all the time.

**The catch:** You can no longer save the last moment afterwards. Normal recordings still work.

Places:

- `HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR\HistoricalCaptureEnabled`

### Turn on Game Mode

*Safe, takes effect at once*

Windows gives the running game priority and holds back updates and driver installations while you play.

**The catch:** Programs in the background get less performance while you play.

Places:

- `HKCU\Software\Microsoft\GameBar\AutoGameModeEnabled`

Sources: <https://support.xbox.com/help/games-apps/game-setup-and-play/use-game-mode-gaming-on-pc>

### Turn off mouse acceleration

*Safe, takes effect at once*

The pointer always travels the same distance, no matter how fast you move the mouse.

**The catch:** Purely a matter of habit: the mouse feels different at first.

Places:

- `SystemParametersInfo SPI_SETMOUSE`

### Turn on optimizations for windowed games

*Safe, takes effect at once*

Older games in windowed mode use the faster path to the screen. That lowers the delay.

**The catch:** A few old games show visual errors with it. Then you switch it off again.

Places:

- `HKCU\Software\Microsoft\DirectX\UserGpuPreferences\DirectXUserGlobalSettings`

Sources: <https://support.microsoft.com/windows/3f006843-2c7e-4ed0-9a5e-f9389e535952>

## Display

### Set a display to its highest refresh rate

*Safe, takes effect at once*

The display shows more images per second. Motion looks smoother and input appears earlier.

**The catch:** The graphics card and the display need a little more power.

Places:

- `ChangeDisplaySettingsEx, refresh rate of the display`

## Graphics

### Turn on hardware GPU scheduling

*Advanced, takes effect after a restart, needs administrator rights*

The graphics card arranges its own work instead of leaving that to the processor.

**The catch:** The effect depends on card, driver and game. Some games run worse with it, and it needs a little graphics memory.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\HwSchMode`

Sources: <https://devblogs.microsoft.com/directx/hardware-accelerated-gpu-scheduling/>

## Power

### Turn off fast startup

*Safe, takes effect at once, needs administrator rights*

When shutting down, Windows also ends the drivers completely and starts fresh the next time.

**The catch:** The PC takes a few seconds longer to start.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power\HiberbootEnabled`

### Turn off power saving of the PCIe link

*Advanced, takes effect at once*

The link to the graphics card and SSD no longer falls asleep when idle.

**The catch:** Slightly higher power use. While gaming the link is awake anyway.

Places:

- `powercfg, active plan, 501a4d13-42af-4429-9fd1-a8218c268e20 / ee12f906-d277-404b-b6da-e5fa1a576df5, on mains`

Sources: <https://learn.microsoft.com/windows-hardware/customize/power-settings/pci-express-settings-link-state-power-management>

### Choose the “Balanced” power plan

*Safe, takes effect at once*

The processor speeds up at once when needed and saves power when idle. Modern processors are tuned for this plan.

**The catch:** A custom power plan is then no longer active, but it is kept.

Places:

- `powercfg /setactive`

### Try the “High performance” power plan

*Advanced, takes effect at once*

The processor stays at a high clock speed even when idle and does not have to wake up first.

**The catch:** More power use, heat and fan noise. Modern processors often show no measurable difference.

Places:

- `powercfg /setactive`

### Stop USB devices from sleeping

*Advanced, takes effect at once*

Windows no longer switches off unused USB devices individually.

**The catch:** Only helps if a mouse, headset or microphone drops out. Otherwise just the power use goes up.

Places:

- `powercfg, active plan, 2a737441-1930-4402-8d77-b2bebba308a3 / 48e6b7a6-50f5-4782-a5d4-53bb8f07e226, on mains`

Sources: <https://learn.microsoft.com/windows-hardware/drivers/usbcon/usb-selective-suspend>

## Windows

### Do not pass updates on to the internet

*Safe, takes effect at once, needs administrator rights*

Your PC no longer sends downloaded updates to other people's PCs on the internet. Devices in your own network may still share them.

**The catch:** Windows Settings will then say that your organization manages this. That refers to this rule.

Places:

- `HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization\DODownloadMode`

Sources: <https://learn.microsoft.com/windows/deployment/do/waas-delivery-optimization-reference>

### Turn off transparency effects

*Safe, takes effect at once*

Windows and the taskbar are drawn without a see-through background.

**The catch:** Windows looks plainer.

Places:

- `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\EnableTransparency`

## Network

### Reset the network card to the maker's values

*Advanced, network drops out briefly, needs administrator rights*

These values differ from the driver's default: the affected properties.

**The catch:** If you changed them on purpose, leave them. The connection drops briefly.

Places:

- `advanced property *RSS of the network card`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>, <https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices>

### Turn off power saving of the network card

*Advanced, network drops out briefly, needs administrator rights*

The card stays awake between two packets: the affected properties.

**The catch:** A few tenths of a watt more. Mainly helps with dropped connections, rarely with ping.

Places:

- `advanced property *EEE of the network card`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>, <https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices>

### Stop bundling network interrupts

*Advanced, network drops out briefly, needs administrator rights*

The card reports every packet at once instead of collecting several.

**The catch:** The gain is in millionths of a second, a trip across the internet takes thousandths. In return the processor has more work.

Places:

- `advanced property *InterruptModeration of the network card`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>, <https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices>

### Let the network card do its part again

*Advanced, network drops out briefly, needs administrator rights*

The card calculates checksums and splits large packets itself. Microsoft recommends this explicitly for low delay too.

**The catch:** The connection drops briefly while this is changed.

Places:

- `advanced property *LsoV2IPv4 of the network card`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>, <https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices>

### Spread network load over several cores

*Advanced, network drops out briefly, needs administrator rights*

Receive Side Scaling spreads incoming data over several processor cores instead of handling everything on one.

**The catch:** The connection drops briefly while this is changed.

Places:

- `advanced property *RSS of the network card`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>, <https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices>

## Devices

### Keep a device awake

*Advanced, takes effect at once, needs administrator rights*

Windows may no longer switch this device off to save power.

**The catch:** Higher power use, shorter battery life on laptops. Some devices need to be switched off for a clean sleep.

Places:

- `MSPower_DeviceEnable of the device (WMI, root\wmi)`

## Startup

### Stop a program from starting with Windows

*Safe, takes effect at once*

Starts with Windows: its command line

**The catch:** The program then only runs when you open it.

Places:

- `HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run\<program>`

### Let a program start with Windows

*Safe, takes effect at once*

Does not start with Windows: its command line

**The catch:** Windows takes a little longer after signing in.

Places:

- `HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run\<program>`

## Restore protection (tweak leftovers)

### Turn processor protection back on

*Safe, takes effect after a restart, needs administrator rights*

Your processor is unprotected against Spectre and Meltdown because these values switch the protection off.

**The catch:** On old processors the protection costs measurable performance, on new ones hardly any.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\FeatureSettingsOverride`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\FeatureSettingsOverrideMask`

Sources: <https://support.microsoft.com/topic/2f965763-00e2-8f98-b632-0d96f30c8c8e>

### Turn protection against foreign devices on a locked PC back on

*Safe, takes effect after a restart, needs administrator rights*

Otherwise devices on Thunderbolt ports can reach the memory even while the screen is locked.

**The catch:** None in everyday use.

Places:

- `HKLM\SOFTWARE\Policies\Microsoft\FVE\DisableExternalDMAUnderLock`

Sources: <https://learn.microsoft.com/windows/security/hardware-security/kernel-dma-protection-for-thunderbolt>

### Turn protection against attacks on programs back on

*Safe, takes effect after a restart, needs administrator rights*

Control Flow Guard and similar protections are switched off. They make it harder for malware to exploit weaknesses.

**The catch:** None that could be measured in games. Some anti-cheat programs require this protection.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\EnableCfg`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\DisableExceptionChainValidation`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\KernelSEHOPEnabled`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\MitigationOptions`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\ProtectionMode`

Sources: <https://learn.microsoft.com/defender-endpoint/exploit-protection-reference>

### Ask again before granting administrator rights

*Safe, takes effect after a restart, needs administrator rights*

At the moment programs get administrator rights without Windows asking you. Malware does too.

**The catch:** Windows asks again when you install something.

Places:

- `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\EnableLUA`
- `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\ConsentPromptBehaviorAdmin`

Sources: <https://learn.microsoft.com/windows/security/application-security/application-control/user-account-control/settings-and-configuration>

### Allow automatic updates again

*Safe, takes effect at once, needs administrator rights*

Right now Windows does not fetch security updates by itself.

**The catch:** Windows occasionally restarts for updates. You can set your active hours.

Places:

- `HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU\NoAutoUpdate`

Sources: <https://learn.microsoft.com/windows/deployment/update/waas-wu-settings>

### Remove the block on virtualization-based security

*Safe, takes effect after a restart, needs administrator rights*

A policy is meant to stop Windows from using its strongest protection against manipulated drivers.

**The catch:** Once the protection runs again, it can cost a few percent in games. Microsoft advises leaving it on.

Places:

- `HKLM\SOFTWARE\Policies\Microsoft\Windows\DeviceGuard\EnableVirtualizationBasedSecurity`
- `HKLM\SOFTWARE\Policies\Microsoft\Windows\DeviceGuard\HVCIMATRequired`

Sources: <https://learn.microsoft.com/windows/security/hardware-security/enable-virtualization-based-protection-of-code-integrity>

## Network (tweak leftovers)

### Reset changed TCP acknowledgements

*Advanced, takes effect after a restart, needs administrator rights*

Changed values make Windows confirm every TCP packet individually. Most games use UDP and do not notice.

**The catch:** If you play one of the few games that use TCP, measure before and after.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{network card}\TcpAckFrequency`
- `HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{network card}\TCPNoDelay`
- `HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{network card}\TcpDelAckTicks`

Sources: <https://learn.microsoft.com/windows/win32/winsock/ipproto-tcp-socket-options>

### Let Windows tune downloads again

*Safe, takes effect at once, needs administrator rights*

Windows is not allowed to fit the receive window to your connection. That slows single downloads a lot, especially from distant servers.

**The catch:** None. The value has no effect on ping in games.

Places:

- `netsh interface tcp set global autotuninglevel`

Sources: <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>

## Scheduling (tweak leftovers)

### Reset priority of the active program

*Advanced, takes effect at once, needs administrator rights*

Win32PrioritySeparation is not at the Windows value. The default already favours the active program.

**The catch:** You will probably notice no difference.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl\Win32PrioritySeparation`

### Reset scheduling for audio and video

*Advanced, takes effect after a restart, needs administrator rights*

These values are meant to favour games. Microsoft documents only one of them, and Windows itself turns values below 10 back into 20.

**The catch:** You will probably notice no difference. A benefit of the changed values is not proven.

Places:

- `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\SystemResponsiveness`
- `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\NetworkThrottlingIndex`
- `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\AlwaysOn`
- `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\NoLazyMode`

Sources: <https://learn.microsoft.com/windows/win32/procthread/multimedia-class-scheduler-service>

### Reset the old timer behaviour

*Advanced, takes effect after a restart, needs administrator rights*

One program with a fast timer speeds up the timer of the whole PC again, as it was before Windows 10 2004.

**The catch:** If you use a program that needs exactly this, leave it.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\GlobalTimerResolutionRequests`

Sources: <https://learn.microsoft.com/windows/win32/api/timeapi/nf-timeapi-timebeginperiod>

## Memory management (tweak leftovers)

### Reset memory management

*Advanced, takes effect after a restart, needs administrator rights*

Changed values interfere with memory management. They date from the days of PCs with very little memory.

**The catch:** You will probably notice no difference.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\DisablePagingExecutive`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\LargeSystemCache`
- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\DisablePageCombining`

### Turn the page file back on

*Advanced, takes effect after a restart, needs administrator rights*

Without it, games and programs crash as soon as memory runs short, even if some still seems to be free.

**The catch:** Windows uses a few gigabytes on the system drive.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PagingFiles`

Sources: <https://learn.microsoft.com/troubleshoot/windows-client/performance/introduction-to-the-page-file>

### Turn faster loading of programs back on

*Advanced, takes effect after a restart, needs administrator rights*

Windows remembers which files a program needs at start. This is switched off.

**The catch:** None.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters\EnablePrefetcher`

## Services (tweak leftovers)

### Turn control of background programs back on

*Advanced, takes effect after a restart, needs administrator rights*

The bam service slows down programs in the background. It is switched off, so they run unrestrained.

**The catch:** None that could be measured.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\bam\Start`

### Start scheduling for audio and video again

*Advanced, takes effect after a restart, needs administrator rights*

The MMCSS service is switched off. Without it, audio can crackle when the processor is busy.

**The catch:** None.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\MMCSS\Start`

Sources: <https://learn.microsoft.com/windows/win32/procthread/multimedia-class-scheduler-service>

### Turn Windows Search back on

*Advanced, takes effect after a restart, needs administrator rights*

The search service is switched off. The Start menu then finds files slowly or not at all.

**The catch:** Windows reads your files once again. That takes a while.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\WSearch\Start`

### Start the SysMain service again

*Advanced, takes effect after a restart, needs administrator rights*

It preloads programs you use often and compresses memory that is rarely used.

**The catch:** On old hard disks it can cause activity shortly after starting.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\SysMain\Start`

### Allow Xbox services again

*Advanced, takes effect at once, needs administrator rights*

Without them Game Pass games, signing in to Xbox and some multiplayer games do not work.

**The catch:** They only start when a game needs them. If you do not need them, leave it.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Services\XblAuthManager\Start`
- `HKLM\SYSTEM\CurrentControlSet\Services\XblGameSave\Start`
- `HKLM\SYSTEM\CurrentControlSet\Services\XboxNetApiSvc\Start`

## Graphics (tweak leftovers)

### Allow fullscreen optimizations again

*Advanced, takes effect at once*

Changed values switch off fullscreen optimizations for all games. According to Microsoft they are just as fast on average, and Alt+Tab is quicker.

**The catch:** If one game runs worse with them, switch them off just for that game.

Places:

- `HKCU\System\GameConfigStore\GameDVR_FSEBehaviorMode`
- `HKCU\System\GameConfigStore\GameDVR_HonorUserFSEBehaviorMode`
- `HKCU\System\GameConfigStore\GameDVR_DXGIHonorFSEWindowsCompatible`

Sources: <https://devblogs.microsoft.com/directx/demystifying-full-screen-optimizations/>

### Reset monitoring of the graphics driver

*Advanced, takes effect after a restart, needs administrator rights*

Microsoft says these values are only meant for driver developers. If the driver hangs, the PC freezes for longer.

**The catch:** None. If a game crashes because of this, the cause is somewhere else.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\TdrLevel`
- `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\TdrDelay`
- `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\TdrDdiDelay`

Sources: <https://learn.microsoft.com/windows-hardware/drivers/display/tdr-registry-keys>

## Power (tweak leftovers)

### Allow power saving for background programs again

*Advanced, takes effect after a restart, needs administrator rights*

Windows may not slow down programs in the background. On laptops and processors with efficient cores that costs performance and battery life.

**The catch:** None for the active program.

Places:

- `HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling\PowerThrottlingOff`

Sources: <https://learn.microsoft.com/windows/win32/procthread/quality-of-service>

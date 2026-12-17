# Troubleshooting

## The window does not open

If the start fails, a message names the file with the details. Otherwise look into `error.log` in the
data folder (`%LOCALAPPDATA%\Ruhepuls`).

You can also start `ruhepuls --no-window` in a terminal and open <http://127.0.0.1:18621/> in a browser.
If Windows or another program has reserved this port, the next free one up to 18630 is used.

## The installer does not start

In companies a policy can forbid scripts. Then `-ExecutionPolicy Bypass` has no effect and only the
administration can help.

## "The program no longer answers"

Ruhepuls ends by itself 30 minutes after the last window was closed. Start it again from the Start
menu.

## Windows asks for administrator rights for "Python"

That is Ruhepuls. The program runs on the official Python runtime, and Windows shows the name of that
program. The helper does one job and ends. If you decline, nothing is changed.

## A change was refused

| Message | Meaning |
| --- | --- |
| Something on the PC has changed since the preview | another program or an update was faster; review again |
| The restore point could not be created | protection is off, services are switched off, or the drive is full; nothing was changed |
| Something else has changed the value in the meantime | an undo would overwrite a newer value; you are asked first |
| Windows did not keep the new value | a policy or another tool sets the value back; the old state was restored |

## The screen stays black after changing the refresh rate

Wait 15 seconds. The old rate comes back by itself.

## The network is gone after a change

Cards restart when a property changes, which takes a few seconds. If it stays away: *History* → *Undo*.
Without a window, in an administrator PowerShell (the names are shown in the history):

```powershell
Reset-NetAdapterAdvancedProperty -Name "Ethernet" -DisplayName "*"
```

## Windows behaves strangely after a change

1. Undo the change under *History* and restart.
2. If Windows does not start properly: hold Shift while choosing *Restart*, then *Troubleshoot* →
   *Advanced options* → *System Restore*, and choose the restore point named "Ruhepuls".

## The measurement of a drive is slow

Hard disks with spinning platters take several minutes. The old result stays visible meanwhile.

## No frames were counted

The game must be running and in the foreground while the recording runs. Some games with protection
against cheating do not let themselves be measured. Record with another tool and open the CSV file.

## Remove everything

*Installed apps* in Windows, or:

```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\Programs\Ruhepuls\app\uninstall.ps1"
```

Changes to Windows stay as they are. Undo them first if you want the old values back.

# Commands

`ruhepuls` without anything opens the window. Everything else works in PowerShell and in the command
prompt. Add `--json` to get data for scripts and `--lang de` or `--lang en` for the language.

Reading needs no administrator rights. For some measurements and changes Windows asks for them; the
question names "Python", because that is the program that runs Ruhepuls.

## Look

```powershell
ruhepuls status
ruhepuls scan
ruhepuls health
ruhepuls info
ruhepuls list
ruhepuls list --all --module power
```

`list` shows short names such as `fast-startup`, or `startup:3` if there are several of a kind. Use
them in the other commands.

## Change and undo

```powershell
ruhepuls notice
ruhepuls plan fast-startup
ruhepuls apply fast-startup --restore-point
ruhepuls history
ruhepuls undo 1
```

- `notice` shows the safety notice and asks for your confirmation. Without it nothing can be changed.
- `plan` shows every value with its old and new state and changes nothing.
- `apply` shows the same plan, then asks. Advanced settings are asked about one by one.

In scripts nobody can answer. There `--yes` confirms the plan, and every advanced setting has to be
named:

```powershell
ruhepuls apply usb-suspend fast-startup --yes --accept-risk usb-suspend
```

## Measure

```powershell
ruhepuls measure pulse --label before
ruhepuls measure network --host example.org
ruhepuls measure trace --seconds 15
ruhepuls measurements pulse
ruhepuls compare --before 1,2,3 --after 4,5,6
```

`measure` knows `pulse`, `network`, `load`, `trace` and `boot`. Frame rates are recorded in the window.

## Restore points and drivers

```powershell
ruhepuls restore-point
ruhepuls restore-point create
ruhepuls restore-point list
ruhepuls driver
```

## In scripts

```powershell
$rows = ruhepuls list --json | ConvertFrom-Json
$rows | Where-Object level -eq 'recommended' | Select-Object short, risk, admin
```

| Exit code | Meaning |
| --- | --- |
| 0 | done |
| 1 | refused or failed, the reason is in the output |
| 2 | the command was not understood |
| 130 | stopped with Ctrl+C |

# Ruhepuls

**Understand your Windows PC, change only what makes sense on it, and prove what the change did.**

[Deutsche Fassung](README.de.md)

![Overview: findings, resting pulse and suggestions](docs/images/overview.png)

*The pictures show an invented PC.*

Most "optimizers" apply the same list of tweaks to every PC. Ruhepuls works the other way round. It
reads your hardware and settings, explains what stands out, shows every value before it changes
anything, and measures before and after. If a change brings nothing, it says so.

*Ruhepuls* is German for resting pulse, after its signature measurement: how calmly does your PC work,
and how often do drivers get in the way of a program?

## What it does

- **Checks** Windows support, crashes, drives, memory profile, graphics driver, Resizable BAR, displays,
  network link, protection. Findings with evidence, no score.
- **Suggests** settings with a reason for *this* PC: Game Mode, refresh rate, power plan, GPU
  scheduling, network card, startup programs and more. [All settings](docs/settings.md)
- **Finds tweak leftovers**: more than 30 values that tweak tools and modified editions of Windows leave
  behind, from switched-off protections to crippled downloads, and puts the defaults back.
- **Measures** interruptions by drivers, DPC and ISR time per driver, ping to router and internet, delay
  under load, frame times and start-up time, and compares both sides honestly.
- **Looks up the graphics driver** for exactly your card at NVIDIA and explains which settings are worth
  it. For AMD and Intel it opens the official page.
- **Frees space**: shows what fills the drive, explains folders, deletes with a way back.
- **Explains popular tweaks** that you should better leave alone, and what to do instead.

## What it does not do

- no "optimize everything" button, no score, no promised frames
- no switching off of Defender, updates or protections
- no writing to the BIOS, to firmware, to physical memory or to monitor data
- no advertising, no telemetry, no account; it only goes online when you ask it to

## Install

Windows 10 (1809) or later, 64-bit. Administrator rights are not needed.

1. Save the installer. You can read it before you start it.

   ```powershell
   irm https://github.com/JanniEinfach/ruhepuls/releases/latest/download/install.ps1 -OutFile "$env:TEMP\ruhepuls-install.ps1"
   ```

2. Start it. It says what it is going to do and asks first.

   ```powershell
   powershell -ExecutionPolicy Bypass -File "$env:TEMP\ruhepuls-install.ps1"
   ```

After that the command `ruhepuls` opens the window. The installer downloads the program from this page
and the official Python runtime from python.org and compares both with their checksums. Run it again to
get a newer version; your data stays. To remove it, use *Installed apps* in Windows.

## Use it

![Review: every value before and after](docs/images/review.png)

Looking and measuring works at once. Before the first change you have to read and accept the safety
notice. Then:

1. *Measure* → take the pulse three times.
2. *Optimize* → choose one setting, read the catch, review, apply.
3. *Measure* again three times and compare.
4. Not better? *History* → undo.

Everything also works in PowerShell:

```powershell
ruhepuls health
ruhepuls list
ruhepuls plan fast-startup
ruhepuls apply fast-startup --restore-point
ruhepuls undo 1
```

[All commands](docs/commands.md), also for scripts with `--json`.

## Safety

Use at your own risk. Every PC is different, and a change can cause instability, lost functions or
lost data. Ruhepuls reduces that risk: exact review, restore point on request, stored old values,
undo for every single change, and no risky operations at all. It cannot take the risk away. Keep a
backup of everything you cannot lose.

How changes are made, what has been tested and what has not: [Risk and rollback](docs/risk-and-rollback.md)

## Documentation

| | |
| --- | --- |
| [Settings](docs/settings.md) | every setting with its catch and exact places |
| [Risk and rollback](docs/risk-and-rollback.md) | classes, restore points, undo, what cannot be undone |
| [Measurements](docs/measurements.md) | what the numbers mean and what they do not |
| [Compatibility](docs/compatibility.md) | requirements, tested PCs, detection |
| [Commands](docs/commands.md) | command line and scripts |
| [Troubleshooting](docs/troubleshooting.md) | if something does not work |
| [Architecture](docs/architecture.md), [decisions](docs/decisions.md), [development](docs/development.md) | for developers |
| [Research notes](docs/research/README.md) | popular tweaks and what came of them; not validated |

## State

Version 0.1.0, the first one. Besides the tests with invented PCs of many kinds, it has run on one real PC
and on virtual machines with Windows 11 on ARM and Windows Server. [What was tried where](docs/compatibility.md#what-has-been-tried)

## License

[MIT](LICENSE): use it, change it, share it, without any warranty. Parts used at run time:
[third-party software](THIRD_PARTY.md)

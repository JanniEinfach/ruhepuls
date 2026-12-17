# Decisions

Short notes on why things are the way they are. Newest last.

## 1. Python's standard library and a local page instead of a framework

Wanted: one code base that reads Windows deeply, a window that can look good, and nothing that has to
be trusted blindly. Python reaches the Windows interfaces through `ctypes`, its standard library
contains server, database and statistics, and Edge is part of Windows. The result has no dependencies
that could be compromised or go out of date.

Considered: PowerShell with WPF (slow for measurements, hard to test), .NET (good, but every user would
have to trust an unsigned program file), Electron or Tauri (large, or a second language).

## 2. No single program file (EXE)

Programs packed into one file by PyInstaller and similar tools are regularly taken for malware by
antivirus software, and the files cannot be read. Ruhepuls is installed as readable source together with
the official, signed Python runtime from python.org. The price: the question for administrator rights
names "Python".

## 3. Installation by a script that is saved first

`irm ... | iex` runs whatever the server sends, unseen. The documented way saves the script, so that it
can be read, and then starts it. The script names every source, asks, and compares checksums.

## 4. The window runs as a normal user

Administrator rights are only requested for a single job, by a helper that ends afterwards. It does not
trust its orders: it looks settings up again and only writes to places on a fixed list.

## 5. Nothing is recommended without a reason for this PC

There is no "maximum performance" preset. A setting is recommended if the hardware needs it, or if it
restores a Windows default whose change does harm. Everything else is called "possible" and points to
the measurements.

## 6. Protection is only ever switched on

The catalogue contains no setting that weakens a protection, a test makes sure of it. Firmware,
physical memory, EDID data and driver packages are explained but not touched.

## 7. No score

A number such as "87% optimized" would be invented. The health checks give findings with evidence, the
comparison speaks of a difference only if it exceeds the natural variation.

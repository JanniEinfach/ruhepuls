# Topics

Status of everything on this page: **not validated**. See the [rules of this folder](README.md).
Checked against the linked documentation in December 2026.

## USB interrupt moderation (xHCI)

**The idea.** A USB controller collects several events before it interrupts the processor. Guides
set the moderation interval to zero, so that every mouse movement is reported at once. The method
was only described for Intel controllers.

**How it is done in the guides.** A hardware tool such as RWEverything
(`http://rweverything.com/downloads/RwX64V1.7.zip`) opens the memory range of the controller, and
the interval register is overwritten by hand in 16-bit mode.

**What people reported**

- The value is back after every restart. That is expected: it is a register in the hardware, not a
  setting that is stored anywhere.
- Writing in the wrong width (8 or 32 bit instead of 16) changes neighbouring registers.
- One wrong digit in the address froze a PC at every attempt, even after reinstalling Windows.
- Some felt a difference, others got regular stutter. Nobody showed a measurement.
- There is no known equivalent for AMD controllers.

**Assessment.** The register exists (Interrupter Moderation, xHCI specification, chapter 5.5.2.2),
but the address differs on every PC and can change with every start. Writing to the wrong place can
freeze the PC or damage data. Without moderation the processor handles far more interrupts, which
can cause the very stutter people want to get rid of.

**Instead.** The driver trace shows whether the USB driver stands out at all. A polling rate of
1000 instead of 8000 Hz relieves the processor without any risk.

## Writing to physical memory

**The idea.** A command line tool writes the same register, so that the change can be repeated at
every start: `https://github.com/cocafe/physmem/releases`

**The example from the notes**

```text
physram.exe -s write16 0x4210C02024 0x1F40
```

**Never run this line.** The address belongs to one single PC. On any other PC it points somewhere
else in memory.

**What was reported.** The aim was to shorten the calls of `Wdf01000.sys` while a USB Wi-Fi stick
(Alfa AWUS036NHV) was under load. The load came from a download with a fixed speed
(`curl.exe -L --limit-rate ...`). Setting the interval to zero made things worse, setting it to
`0x1F40` (8000 × 250 ns = 2 ms) made them better. In other words: *more* moderation helped in this
case, the opposite of what the guides recommend. The author himself called it case-specific.

**Assessment.** A single PC, a single device, no description of the measurement. It proves nothing
about other PCs. Ruhepuls contains no function that writes to physical memory.

## Network card settings

**The idea.** Switch off offloads, power saving and interrupt moderation, raise the buffers, and the
grade of a bufferbloat test goes from F to A.

**What people reported**

- One person went from F to A, others saw no change. Several experienced people wrote that there is
  no best setting, only trying.
- Wi-Fi cards do not offer every value, `NumberOfReceiveQueues` for example. That is normal: the
  driver decides what exists.
- Questions about high upload delay, jitter and a delay of 54 ms on an idle line.

**Assessment**

- Microsoft recommends *enabling* static offloads for low latency and warns that switching interrupt
  moderation off costs processor time:
  <https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics>
- Interrupt moderation delays a packet by microseconds. A trip across the internet takes
  milliseconds, a thousand times as long.
- A bad bufferbloat grade comes from the queue in the router or at the provider. A setting in
  Windows cannot shorten it, queue management in the router (SQM) can.
- The delay on an idle line depends on distance and provider.

**Instead.** Ruhepuls measures the way to the router, the way to the internet and the delay under
load separately. It only offers values the driver itself lists, and it names the trade-off.

## Stripping graphics drivers

**The idea.** Download the driver, extract it, delete unwanted folders, start `setup.exe`. A video of
the procedure was linked: `https://streamable.com/n17d7n` (third-party upload, not checked). A tool
does the same with a selection list: <https://www.techpowerup.com/download/techpowerup-nvcleanstall/>.
For AMD a "Radeon slimmer" was mentioned.

**What people asked.** Whether HDCP goes away (no), whether more can be removed than with the tool
(possibly), what must stay for a single game. "NVIDIA PowerMizer Manager", a small tool for clock
states of the graphics card, was only named.

**Assessment.** It saves space and background programs, but rarely measurable performance. Removing
too much breaks sound over HDMI, game profiles, PhysX or the control panel. A changed package also
loses the integrity of the maker's signature as a whole.

**Instead.** The installer of NVIDIA offers "Custom" and a clean installation, AMD offers "Factory
Reset". Ruhepuls explains the parts of the package and asks NVIDIA which driver is current for
exactly this card.

## Hidden BIOS values with setup_var

**The idea.** A BIOS contains more settings than its menus show. They can be found by extracting the
firmware and changed from a UEFI shell.

**The tools**

- <https://github.com/LongSoft/UEFITool/releases/tag/A72>
- <https://github.com/LongSoft/IFRExtractor-RS/releases/tag/v1.6.0>
- <https://github.com/datasone/setup_var.efi/releases/tag/0.3.1>, and an older version that some
  needed: <https://github.com/datasone/setup_var.efi/releases/download/0.2.3/setup_var.efi>
- <https://github.com/ab3lkaizen/setupvar-builder/releases/tag/1.1.0>
- <https://github.com/pbatard/UEFI-Shell/releases>, sometimes an older shell such as 24H2

**Two notations of the same command.** Versions of the tool expect different ones:

```text
setup_var.efi 0x3EE 0x0 -s 0x1 -n PchSetup
setup_var.efi Setup:0x3EE=0x0
```

A [batch file](snippets/convert-setupvar.bat.txt) converts the first into the second. **It contains
a serious mistake:** it always writes `Setup:` and drops the name of the real variable store
(`PchSetup` in the example) as well as the size. The converted command writes to a different place
than the original one. The notes also suggested letting a chatbot convert the script, which is just
as risky.

**Known obstacles**

- Secure Boot has to be off for the shell.
- ASUS boards: Setup > Tool > "Publish HII Resources" has to be enabled.
- ASRock boards: Setup > Advanced > "UEFI Variables Protection" > "Password protection of Runtime
  Variables" has to be disabled.
- "Missing setting" means that the BIOS file belongs to another version than the installed BIOS.
- If the BIOS file cannot be opened, guides use a tool that dumps the BIOS of the board.
- The current value is usually the default ("Auto"). One person found the same list as with another
  tool for hidden values (SCEWIN).

**Two questions from the notes.** Hidden BIOS values do not make a memory upgrade "work better": if
Windows shows all 32 GB, they are in use. A second module does help a laptop such as the HP 255 G9
with a Ryzen 5 5625U, because its graphics share the memory and two channels double the bandwidth.

**Assessment.** The addresses belong to one board and one BIOS version. A wrong write can keep the PC
from starting, and then only a BIOS flashback or a programmer helps. Ruhepuls writes no firmware
variables.

**Instead.** The settings with the largest effect are in every BIOS menu: the memory profile (XMP or
EXPO), Resizable BAR and an up-to-date BIOS. The health checks say if one of them is missing.

## Power saving of all devices

**The idea.** [A script](snippets/device-power-off.ps1.txt) clears the box "Allow the computer to
turn off this device to save power" on every device at once.

**Assessment.** The script does what it says, but it does not remember what was set before, so there
is no way back. Devices that need to be switched off for sleep keep the PC awake or fail after
waking up, and laptops lose battery life.
<https://learn.microsoft.com/windows-hardware/drivers/usbcon/usb-selective-suspend>

**Instead.** Ruhepuls shows keyboards, mice, hubs and network cards by name, changes one device at a
time and keeps the previous state.

## MMCSS

The Multimedia Class Scheduler Service gives programs for audio and video priority at regular
intervals. Documentation:
<https://learn.microsoft.com/windows/win32/procthread/multimedia-class-scheduler-service>

**Two contradicting scripts** were in circulation: [one](snippets/mmcss-configure.bat.txt) sets up
the service and five values, [the other](snippets/mmcss-off.bat.txt) switches the service off.

| Value | In the script | Assessment |
| --- | --- | --- |
| `MMCSS\Start` | 2 or 4 | 2 is the default. 4 switches the service off, audio can then crackle under load |
| `bam\Start` | 1 or 4 | 1 is the default. 4 switches off control of background programs |
| `SystemResponsiveness` | 10 | Documented. Values below 10 and above 100 become 20, others are rounded down to tens |
| `NetworkThrottlingIndex` | `4294967295` | Not documented as a setting for games. Only matters while multimedia is playing |
| `AlwaysOn`, `NoLazyMode` | 1, 2 | Not documented |

**Instead.** Ruhepuls shows deviations from the default, explains them and resets them. The resting
pulse shows whether a change had any effect.

## Switching protections off

**The idea.** [A script](snippets/mitigations-off.bat.txt) disables every process mitigation, deletes
the rules for single programs and switches off VBS, HVCI, SEHOP, Control Flow Guard and the
protection against devices on a locked PC. <https://www.grc.com/inspectre.htm> shows the state of the
Spectre and Meltdown protection.

**Assessment.** The script opens the PC to attacks that Windows has blocked for years. The deleted
rules (`Image File Execution Options`) also contain entries of other programs and cannot be brought
back. Some anti-cheat programs refuse to start without Control Flow Guard. On processors from 2019 on
the protection costs little: memory integrity has hardware support since Intel Kaby Lake and AMD
Zen 2.
<https://learn.microsoft.com/defender-endpoint/exploit-protection-reference>

**Instead.** Ruhepuls switches no protection off. It recognises the traces of such scripts and offers
to restore the Windows default.

## Removing Microsoft Defender

**The idea.** <https://github.com/ionuttbara/windows-defender-remover> deletes the protection from
Windows.

**Assessment.** The PC is left without protection, updates can fail, and there is no reliable way
back short of repairing Windows.

**Instead.** If the scanner demonstrably slows a game down, exclude its folder:
<https://learn.microsoft.com/defender-endpoint/configure-exclusions-microsoft-defender-antivirus>

## Other tools

| Tool | What it is for | Remark |
| --- | --- | --- |
| PresentMon, <https://github.com/GameTechDev/PresentMon/releases/tag/v2.1.1> and <https://game.intel.com/us/intel-presentmon/> | measures frame times | Ruhepuls downloads version 2.6.1 on request and checks checksum and signature |
| Autoruns, <https://learn.microsoft.com/en-us/sysinternals/downloads/autoruns> | shows every way a program can start with Windows | by Microsoft, useful |
| Custom Resolution Utility, <https://www.monitortests.com/forum/Thread-Custom-Resolution-Utility-CRU> | custom resolutions and refresh rates | a wrong value can leave the screen black; safe mode helps then |
| EaseUS Disk Copy, <https://www.easeus.com/disk-copy/home-edition/> | copies a drive to a new SSD | commercial; check the copy before erasing the old drive |
| IObit Unlocker, <https://www.iobit.com/en/iobit-unlocker.php> | releases locked files by force | a restart releases them as well |
| WinUtil, <https://github.com/ChrisTitusTech/winutil> | collection of Windows settings, started from PowerShell | model for starting a program with one command, no code was taken |

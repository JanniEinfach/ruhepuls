# Research notes

These notes collect ideas that circulate in tweak guides and chat groups. They were the starting
point of this project. **Nothing in this folder is validated, and nothing in it is run by
Ruhepuls.** The notes are kept so that everybody can see what was looked at, what came of it and
why.

Rules for this folder:

- Every topic, link, command and script from the original collection is kept, rewritten in neutral
  words. People, channels and communities are not named.
- Scripts are stored as `.txt` in [`snippets`](snippets), so that nobody starts them by accident.
  Their content is unchanged apart from removed credits. Known mistakes are described, not repaired.
- A claim only moves into the program after it has been checked against documentation of the maker
  of Windows, the driver or the hardware, and after the way back has been tested.

| Topic | Verdict | What Ruhepuls does instead |
| --- | --- | --- |
| [USB interrupt moderation (xHCI)](topics.md#usb-interrupt-moderation-xhci) | not validated, risky | explains it, measures drivers |
| [Writing to physical memory](topics.md#writing-to-physical-memory) | not validated, risky | never does it |
| [Network card settings](topics.md#network-card-settings) | partly documented | offers only what the driver offers, measures three delays |
| [Stripping NVIDIA drivers](topics.md#stripping-graphics-drivers) | little to gain | explains the parts of the package |
| [Hidden BIOS values](topics.md#hidden-bios-values-with-setup_var) | not validated, can brick a PC | explains it, names safe BIOS settings |
| [Device power saving](topics.md#power-saving-of-all-devices) | harmful as a blanket change | one device at a time |
| [MMCSS](topics.md#mmcss) | mostly undocumented values | shows and resets deviations |
| [Switching protections off](topics.md#switching-protections-off) | harmful | detects it and switches them back on |
| [Removing Defender](topics.md#removing-microsoft-defender) | harmful | explains exclusions |
| [Other tools](topics.md#other-tools) | mixed | uses PresentMon, links to the rest |

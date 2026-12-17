# Compatibility

## Requirements

- Windows 10 version 1809 (build 17763) or later, or Windows 11, 64-bit, x64 or ARM64
- Microsoft Edge (part of Windows), Chrome, Brave or Vivaldi for the window; otherwise the default
  browser shows the same page
- no administrator rights for installation, inspection and most measurements

## What has been tried

Ruhepuls is young. This table says honestly what was tried where.

| PC | How |
| --- | --- |
| Windows 11 25H2, AMD Ryzen 7 (AM4), NVIDIA RTX 30, DDR4, Ethernet, two displays, VPN | real PC: detection, measurements, window, command line, installer |
| Windows 11 Enterprise 25H2 on ARM64 (virtual machine) | every change: tests, installer, detection, command line |
| Windows Server 2022 (virtual machine) | every change: tests, installer, detection, command line |
| Windows Server 2025 (virtual machine) | every change: tests, window |
| Intel hybrid processor, RTX 40, DDR5 | invented data in the automatic tests |
| Ryzen X3D with two dies | invented data |
| Office laptop, Intel graphics, Wi-Fi, one memory channel | invented data |
| Virtual machine without graphics driver | invented data |
| PC on which Windows reveals nothing | invented data |
| Windows 10, AMD and Intel graphics cards, real laptops | **not tried yet** |

Reports from other PCs are welcome: *My PC* → *Copy report* contains no names, paths or serial numbers.

## How hardware is detected

| What | Source | If it is missing |
| --- | --- | --- |
| Processor, cores | WMI, `GetLogicalProcessorInformationEx` for fast and efficient cores | "not available" |
| Microcode | registry | health check says "could not be read" |
| Memory | SMBIOS through WMI; rated speed from the part number of known brands, marked as such | total size only |
| Memory channels | names of the slots; marked as estimated if unclear | "not available" |
| Graphics | WMI and vendor number; readings from `nvidia-smi` for NVIDIA | no readings |
| Hardware GPU scheduling | `D3DKMTQueryAdapterInfo`, so it shows what is *active*, not what is set | not offered |
| Resizable BAR | BAR1 size compared with the graphics memory (NVIDIA) | "not available" |
| Displays | `EnumDisplaySettingsEx`, name and range from the EDID | device name |
| Network cards | `Get-NetAdapter`, only values the driver lists | not offered |
| Drives | `Get-PhysicalDisk`, `Get-Volume` | "not available" |
| Stability | event log of the last 30 days | "could not be read" |
| Protection | `Win32_DeviceGuard`, Security Center, Secure Boot state | "not available" |

Nothing is guessed silently. Whatever fails is listed under *My PC* → *Could not be read*.

Not detected: VRR and HDR state of displays, temperature of the processor, XMP profiles stored in the
memory modules, firmware settings of the mainboard.

## Support of Windows versions

The health check knows the end of support for Home, Pro, Enterprise and Education as published by
Microsoft in December 2026. LTSC editions and Windows Server have other dates and are shown as "unknown
version".

## Modified editions of Windows

Slimmed-down editions often lack services or parts. Ruhepuls reads what is there and shows changed
defaults under *Tweak leftovers*. Restore points need the services `VSS` and `swprv`; if they are
switched off, the window says so.

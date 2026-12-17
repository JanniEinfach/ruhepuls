# Measurements

Every number in Ruhepuls was read from your PC. If something has not been measured, the window says
so. There is no score, no percentage of "health" and no estimate of frames you might gain.

## What is easily mixed up

| Term | What it means | Where to measure |
| --- | --- | --- |
| Average frame rate | frames per second over the whole recording | Frame rate |
| 1% low | average of the slowest 1% of all frames, shown as a rate; describes stutter | Frame rate |
| Frame time | time one frame takes; the 99th percentile is the time 99% stay below | Frame rate |
| Input lag | time from a click to the picture; needs support by the game or a camera | only "click to image" from PresentMon, if available |
| Interruptions (DPC, ISR) | moments in which drivers take the processor away from programs | Resting pulse, driver trace |
| Ping | time to a server and back | Network |
| Delay under load | additional ping while the line is full ("bufferbloat") | Network, under load |

## Resting pulse

A thread with the highest normal priority reads the clock for 20 seconds without a break, pinned to
the core that handles most interrupts. If the clock jumps by more than 10 µs, something else had the
core. Shown are the longest jump, the share of lost time and how often jumps of a certain length
occur. Every point of the line is the *longest* jump of its time span, so no spike is hidden.

- It is **not** input lag and **not** a frame rate.
- The core with most interrupts is the worst case. Other cores are calmer.
- Leave the PC alone while it runs. Programs at work show up as jumps.
- For comparison: the numbers were checked against the DPC and interrupt counters of Windows.

## Driver trace

Windows can log the start and end of every interrupt routine (ISR) and deferred procedure call (DPC).
Ruhepuls records this for 15 seconds, matches the addresses with the loaded drivers and shows the
share of one core, the longest call and calls over 100 µs. Microsoft advises drivers to stay below
100 µs. The trace needs administrator rights, changes nothing and is deleted after evaluation.

A single long call is normal. A driver that is long all the time, or that has a 99th percentile above
500 µs, stands out.

## Network

Sixty small requests (ICMP) go to your router and to two well-known servers (1.1.1.1 and 8.8.8.8), and
if you like to a server of your own. Shown are the median, the variation from one request to the next,
the longest and the loss.

*Under load* fills the line for 8 seconds in each direction with data from and to
`speed.cloudflare.com` and measures the ping meanwhile. This transfers up to a few hundred megabytes.

## Frame rate

Ruhepuls uses PresentMon by Intel. It is downloaded from the official release page when you ask for it
and only used if checksum and signature are right. It watches what programs hand to the screen and
does not reach into the game. Recordings from PresentMon, CapFrameX and FrameView can be opened as CSV.

- *Stutters* are frames that took more than twice as long as the median, and at least 8 ms longer.
- If the graphics card was busy for at least 95% of the median frame time, it limits the frame rate.

Some anti-cheat programs do not like measuring tools. Read the rules of the game first.

## Start-up time

Read from the log of Windows itself (Diagnostics-Performance, event 100). "Until the desktop" is the
main path, "total" includes the programs that start with Windows.

## Before and after

One run says little, because every value varies. Measure at least three times, change **one** thing,
measure three times again. Ruhepuls compares the averages with the natural variation of both groups
(two standard errors). It only speaks of "better" or "worse" if the difference is larger. Otherwise
the answer is "no difference can be shown", and that is a result, too.

The power plan, driver, VPN and goal are stored with each run. If they differ, you get a warning.

## What Ruhepuls does not measure

- **Processor temperature and clock speed**: this needs a driver in the kernel of Windows, which
  Ruhepuls does not bring. HWiNFO is a good tool for it.
- **Temperature and load of AMD and Intel graphics**: only NVIDIA cards are read (with `nvidia-smi`,
  which is part of the driver).
- **Input lag from the hand to the eye**: needs a camera or a sensor.

# Risk and rollback

## Three classes

| Class | Meaning | What you have to do |
| --- | --- | --- |
| **Safe** | intended by Windows, easy to undo, no known danger | confirm the review |
| **Advanced** | the effect depends on hardware, driver and game; can cost power, heat or a short loss of network | confirm the review *and* tick a box for this one setting |
| **Risky** | can make the PC unstable, insecure or unable to start | Ruhepuls does not carry these out, it only explains them |

Going back to a Windows default is marked *safe* when it restores a protection, and *advanced*
otherwise, because somebody may have changed the value on purpose.

There is no button that applies everything. "Select all safe recommendations" only ticks boxes; the
review follows all the same.

## What happens when you apply something

1. **Review.** The present values are read and shown next to the new ones, together with the catch,
   the class and whether a restart is needed. The review gets a fingerprint.
2. **Restore point** (if you want one and administrator rights are needed). If Windows does not create
   it, nothing is changed.
3. **Second check.** If anything differs from the review by now, nothing is applied.
4. **Change.** Each value is written and read back. If one step fails, the earlier steps of the same
   setting are put back at once.
5. **History.** Setting, time, old and new values, result and restore point are stored.

A new refresh rate is on probation: if nobody confirms within 15 seconds that the picture is fine, the
old rate comes back by itself. The clock runs in the program, not in the window.

## Undo

Every applied change can be undone on its own under *History* or with `ruhepuls undo NUMBER`. Undo
writes back exactly the state from before, including "the value did not exist". If something else has
changed the value in the meantime, Ruhepuls says so and asks first.

### How well is this tested?

| Kind of change | Automatic tests | Tried on a real PC |
| --- | --- | --- |
| Registry values (user) | write, read back, undo, every value type, missing keys | yes, in a key of its own |
| Registry values (system) | list of permitted places, refusal of all others | same value written back through the helper |
| Power plan values | write and undo on a copied plan | yes, on the copy |
| TCP receive window, power switch of a device | with replaced Windows | same value written back through the helper |
| Refresh rate | probation and way back, with replaced Windows | only read |
| Network card properties | with replaced Windows | **only read** |
| Restore point | refusal and success, with replaced Windows | yes, created and listed |

Writing to a network card has not been tried on real hardware yet. If you use it, note the old value
shown in the review.

## Restore points

A restore point is a service of Windows. It brings back system files, drivers and the registry.

It does **not** bring back your documents, deleted files, BIOS settings, values inside devices, or the
content of other drives. It is not a backup. Keep one of your own for everything you cannot lose.

Windows normally creates at most one restore point in 24 hours. Ruhepuls sets the documented value
`SystemRestorePointCreationFrequency` to 0 for the moment of creation and puts the old state back
right afterwards. If protection of the system drive is off, Ruhepuls offers to switch it on.

## Deleting files

Files you delete go to a holding area on the same drive first and can be brought back. The space only
becomes free when you empty it. Where a button says "permanently", and for caches that fill up again
by themselves, there is no way back.

Ruhepuls refuses to delete Windows, installed programs, its own files, keys in `.ssh` and `.gnupg`,
your personal folders themselves (their content may go) and every folder you have excluded. Links are
never followed. Files in use stay.

## What cannot be undone

- "Remove old update leftovers" (DISM component cleanup): older updates can then no longer be
  uninstalled. The button says so.
- Emptying the holding area, the recycle bin or a cache.

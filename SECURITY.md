# Security

## Report a problem

Please do not open a public issue for a security problem. Use *Security* → *Report a vulnerability* on
the page of this repository. Describe what an attacker could do and how to reproduce it.

## What the program protects against

- **Websites.** The program listens on 127.0.0.1 only, checks the host name, refuses requests started by
  other sites, and demands a key that is new on every start. The page allows no foreign content.
- **Other users of the same PC.** Several people can be signed in at once, and 127.0.0.1 belongs to all of
  them. Connections are only accepted from programs that run under your own account, and a program that
  already waits on the port is only trusted if it is yours.
- **Wrong changes.** A change needs the accepted notice and a review whose fingerprint still fits. Every
  setting that is not safe has to be accepted on its own.
- **Abuse of the helper.** The helper with administrator rights accepts only known actions. It receives
  the checksum of its order on the command line, looks settings up in the catalogue again and writes only
  to places on a fixed list. The user's own lists are ignored.
- **Swapped tools.** PresentMon is only used if checksum and signature fit, and runs from a folder only
  administrators can write to.
- **Deleting too much.** Every path goes through one guard. Links are not followed.

## What it cannot protect against

- **Malware that already runs under your account.** The program is installed for one user without
  administrator rights, so other programs of that user could change its files. Windows does not treat the
  question for administrator rights as a security boundary either. If your PC is infected, clean it first.
- **Shared folders.** A portable copy in a folder others may write to can be changed by them. Keep it in
  your user folder.
- **Switched-off questions.** If Windows is set to grant administrator rights silently, it does so for
  Ruhepuls as well. Ruhepuls reports this setting under *Tweak leftovers*.

## Data

There is no telemetry. Connections are only made when you start them: to `nvidia.com` and
`geforce.com` (driver lookup, sends the number of the card's model), to 1.1.1.1 and 8.8.8.8 (ping), to
`speed.cloudflare.com` (line under load) and to `github.com` (PresentMon). Serial numbers are not
collected. The report under *My PC* contains no names, paths or serial numbers.

## Releases

Releases are built by GitHub Actions from the tagged source and come with checksums and an attestation.
See [development](docs/development.md#build-a-release) for how to check them.

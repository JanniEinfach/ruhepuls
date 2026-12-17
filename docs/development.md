# Development

Needed: Windows, Python 3.12 or later, [Ruff](https://docs.astral.sh/ruff/) for style, Node.js for the
browser tests. The program itself needs no packages.

## Run it

```powershell
python start.py
```

A folder named `data` next to `start.py` keeps your own data out of the way of the development copy.

To work on the window without touching your PC, use an invented one:

```powershell
python tests/demo.py --machine office_laptop
```

Machines: `amd_gamer`, `intel_hybrid`, `two_die_x3d`, `office_laptop`, `virtual_machine`, `nothing`.

## Tests

```powershell
python -X utf8 -m unittest discover -s tests
```

```powershell
ruff check . ; ruff format --check .
```

Browser tests, in `tests/ui`:

```powershell
npm install ; npm test
```

The tests change nothing on the PC. Registry tests use a key of their own, power plans a copy that is
removed again, everything else a replaced Windows. Never add a test that writes to real settings.

## Add a setting

1. Find documentation of the maker of Windows, the driver or the hardware. Without it the setting does
   not go in.
2. Add it to `ruhepuls/catalog`, with a reason that depends on the PC. Leftovers of tweak tools go into
   `defaults.json`, which needs the Windows default.
3. If the helper has to write to a new place, add it to the list in `catalog/__init__.py`.
4. Write title, effect and catch in **both** files in `ruhepuls/texts`. The catch is not optional.
5. Add a test with at least one PC on which the setting must *not* appear.
6. Run `python tools/make_docs.py`.

## Build a release

```powershell
python tools/build.py --repository OWNER/NAME
```

`dist` then holds the zip, the installer with the checksum inside and `SHA256SUMS`. The same files give
the same zip on every PC: check out a tag, build it and compare the checksums with those of the release.

Releases are built by the workflow in `.github/workflows/release.yml`, never by hand, and come with an
attestation:

```powershell
gh attestation verify ruhepuls-0.1.0.zip --repo OWNER/NAME
```

To try the installer without a release:

```powershell
powershell -ExecutionPolicy Bypass -File installer/install.ps1 -Source .
```

## Style

- Code and comments in English, short, about the *why*.
- Functions that read are separate from functions that change.
- Errors that reach the window are keys of the text catalogue, details go into the log.
- Text in the window is plain language first. Technical names belong into the details.

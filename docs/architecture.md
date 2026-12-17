# Architecture

```text
 window (Edge, no address bar)        command line
        |  HTTP on 127.0.0.1               |
        v                                  v
   server.py -> api.py -> jobs.py       cli.py
                   \                     /
                    +---> service.py <--+
                          |    |    |    \
              inventory --+    |    |     +-- measure, drivers
              catalog ---------+    |     +-- storage
                               core/engine.py
                               |          \
                       user rights         core/elevate.py -> privileged.py (helper, administrator)
                               \          /
                              core/handlers.py  (one per kind of change)
```

| Part | Job |
| --- | --- |
| `core/model.py` | vocabulary: risk, step, advice, setting |
| `core/handlers.py` | how to read, write and compare each kind of value; undo is always "write the old state" |
| `core/engine.py` | plan, fingerprint, apply, read back, roll back, undo |
| `core/elevate.py`, `privileged.py` | short-lived helper with administrator rights and its list of permitted actions |
| `core/loopback.py` | makes sure that only programs of the same user can talk to the running program |
| `core/history.py`, `core/consent.py` | SQLite log of changes and measurements; accepted notice with version and time |
| `inventory/` | asks Windows; `profile.py` turns raw readings into facts with their source |
| `catalog/` | every setting, judged for this PC and goal; `defaults.json` lists traces of tweak tools |
| `measure/` | pulse, driver trace, network, frame rate, health checks, honest statistics |
| `storage/` | measures drives, explains folders, deletes with a holding area and a guard |
| `texts/` | German and English, used by window and command line alike |
| `web/` | the window: plain HTML, CSS and JavaScript modules, no build step, no packages |
| `scripts/` | the only PowerShell code that is ever run, plain files with JSON answers |

The window knows nothing about Windows. It shows what `service.py` returns and can be replaced without
touching the rest.

## A change, step by step

1. The catalogue builds a `Setting` with `Step`s: kind, place and wanted state.
2. `Engine.plan` reads the present states. The fingerprint covers setting, place, old and new value.
3. The window shows the plan. `apply` sends the ids, the fingerprint and the accepted risks back.
4. Steps without administrator rights run in the program itself. This matters: the helper may run as
   another user, and `HKCU` would then be the wrong one.
5. For the rest the helper starts. It gets an order by file and its checksum on the command line,
   builds the catalogue again, compares the fingerprint and checks every place against a fixed list.
6. Each value is written and read back. On failure the setting is rolled back.

## Data

Everything lies in `%LOCALAPPDATA%\Ruhepuls`, or in a folder `data` next to `start.py` if it exists
(portable):

| File | Content |
| --- | --- |
| `config.json` | language, goal, excluded folders |
| `consent.json` | version and time of the accepted notice |
| `inventory.json` | last readings, without serial numbers |
| `history.db` | changes with old and new values, measurements |
| `storage/` | measurement of the drives, deletion log, previews, `own.json` with your own entries |
| `stash/` | holding area |
| `tools/` | PresentMon, if downloaded |
| `error.log` | technical details of errors |

### Your own entries for the storage page

`storage/own.json` has the same format as [`known.json`](../ruhepuls/storage/known.json): `items`,
`folders` and `areas`. Entries with the same `id` replace the built-in ones. The helper with
administrator rights ignores this file.

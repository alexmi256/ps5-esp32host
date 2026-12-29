# PS5 ESP32 Host — Relapse and ElNino

A standalone Wi-Fi host for the **Relapse** and **ElNino** PS5 exploit chains,
built for the **ESP32-S3-WROOM-1 N16R8** (16 MB flash, 8 MB octal PSRAM).

The ESP32 serves both exploit sites and their payload files; the exploit itself
runs on the PS5. No Raspberry Pi, Docker, or computer web server is required
after flashing.

## Supported firmware

| Exploit | PS5 firmware |
| --- | --- |
| Relapse | 7.00 through 13.60 |
| ElNino | 14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42 |

The homepage inspects the PS5 browser's user agent and redirects any **14.x**
console to `/elnino/`. Relapse serves 7.00–13.60; other 14.x versions land on
ElNino's unsupported page.

ElNino comes from [BreadJS/elnino](https://github.com/BreadJS/elnino) by
BreadJS, Ascend and GK1899. It is pinned in this repository as a git submodule
(`elnino/`, declared in `.gitmodules`). The exact upstream commit is recorded
in the build's `elnino.lock.json` and `payloads.lock.json`, and in the release
tag suffix `-elnino-<short-sha>`.

## Download and flash

Ready-to-flash images are on the
[Releases page](https://github.com/alexmi256/ps5-esp32host/releases). Every
published release names its bundled payload versions and automatically contains
the full image plus the no-ShadowMountPlus variant.

| Asset | Use |
| --- | --- |
| `ps5-host-n16r8.zip` | Extract on Windows and run `py flash.py --port COM5` (recommended) |
| `ps5-host-n16r8.bin` | Complete 16 MB image for `esptool`/ESP-IDF at offset `0x0` |
| `SHA256SUMS` | Check the full image with `sha256sum -c SHA256SUMS` |
| `payloads.lock.json` | Exact upstream payload releases and ElNino commit baked into the build |
| `elnino.lock.json` | ElNino commit and hashes of its staged runtime files |
| `ps5-host-n16r8-noshadowmount.zip` | No-ShadowMountPlus variant package (extract and run `py flash.py`) |
| `ps5-host-n16r8-noshadowmount.bin` | Complete 16 MB no-ShadowMountPlus image at offset `0x0` |
| `SHA256SUMS-noshadowmount` | Check the variant image and zip |

### Flash steps

1. Download `ps5-host-n16r8.zip` from the newest release and extract it.
2. Install Python 3 if needed.
3. Connect the board with a USB **data** cable, preferably through its UART
   connector.
4. Find the COM port in **Device Manager → Ports (COM & LPT)**.
5. Open PowerShell inside the extracted folder and run:

   ```powershell
   py -m pip install "esptool>=4.8,<5"
   py flash.py --port COM5
   ```

   Replace `COM5` with your port. The script verifies the image checksum and
   detected 16 MB flash before writing the firmware and site.

6. Press **RESET** after flashing and keep the board powered by USB.

If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, then retry.
For transfer errors, use `py flash.py --port COM5 --baud 115200`.
Do not use this firmware on other ESP32 variants or different flash/PSRAM
layouts.

### Successful flash

![Successful ESP32-S3 firmware write and verification](firmware/esp32s3/docs/flash-success.png)

The screenshot shows an ESP32-S3 with 8 MB PSRAM and 16 MB flash writing the
complete 16,777,216-byte image at `0x00000000`, followed by **Hash of data
verified** and **Flash complete**. This confirms a physical-board flash, not
end-to-end PS5 testing.

## Connect the PS5

| Setting | Value |
| --- | --- |
| Wi-Fi network | `PS5-Host` |
| Password | `ps5offline` |
| IP address | Automatic |
| DHCP hostname | Do not specify |
| DNS | Automatic |
| MTU | Automatic |
| Proxy | Do not use |
| Host address | `192.168.4.1` |

Open **User's Guide** on the PS5 and proceed past the local certificate prompt
if one appears. If automatic DNS does not work, set `192.168.4.1` as primary
DNS.

The hotspot has no Internet connection, so an Internet/PSN test can fail while
local hosting works.

## Payload delivery

### Relapse (7.00–13.60)

After the exploit starts the ELF loader, press **R2** to send:

1. `kstuff.elf`
2. `shadowmountplus.elf`

### ElNino (14.x, automatic)

After **Jailbreak complete**, the staged overlay sender runs automatically:

1. Wait **15 seconds** for `elfldr` and the console to settle.
2. Request `/send-payloads?file=kstuff.elf`.
3. Poll `GET /relay-status?file=kstuff.elf` until the relay reports `done` or
   `error` (elfldr download/spawn complete).
4. Wait **10 seconds**.
5. Request `/send-payloads?file=shadowmountplus.elf` and poll its relay status.

`hello_world.elf` stays bundled for manual diagnostics only. nanoDNS is not
bundled or sent.

For each request, the board sends elfldr's HTTP loader request
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's DHCP IP
on port 9021. `pipe=0` keeps the spawned payload from inheriting elfldr's client
connection.

**Offline adaptation.** The staged build suppresses upstream ElNino's online
Payload Manager auto-load (a top-level navigation to `raw.githubusercontent.com`),
which is unreachable on this offline AP and would navigate away from the relay
page. The `pldmgr` ELF is not bundled.

**No post-boot console calls.** The overlay performs no post-boot native
syscall or arena calls; that path was removed after it caused CE-108262-9.

**Relay diagnostics.** `/send-payloads?file=<name>` also works manually:

- Query values are percent-decoded; extra parameters are ignored.
- Only exact allowlisted bundled filenames are accepted.
- The target is the requesting IPv4 peer, or the last DHCP-assigned station IP.
- Returns HTTP 409 while another relay is running.
- Error responses include the reason in the body, which the overlay logs.

`GET /relay-status` returns JSON with `file`, `state`
(`idle`/`running`/`done`/`error`), `connected`, elfldr HTTP `status`, drained
`bytes` and `detail`. It returns 200 with state `idle` before the first job.

Payload ELFs under `/payloads/` are served with an explicit `Content-Length`
from a PSRAM buffer because elfldr's HTTP URI client requires it (chunked
responses fail silently). Site assets remain chunked.

> **Note:** The automatic sender is new/experimental and should be validated on
> a real 14.x console. Firmware ranges describe exploit support; individual
> payload compatibility and exploit stability can vary. Hosting the page does
> not guarantee a successful exploit run. Reload or reboot the console if the
> exploit stalls or crashes.

## Bundled PS5 payloads

The console-side payloads are not vendored by hand.
`firmware/esp32s3/tools/payloads.py` downloads them from upstream releases and
pins tag, size and SHA-256 in
[`payloads/payloads.lock.json`](payloads/payloads.lock.json).

| Bundled file | Source |
| --- | --- |
| `hello_world.elf` | Test payload built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0); sends a `Hello, world!` system notification; bundled for manual diagnostics only |
| `kstuff.elf` | [ElKerninoStuff `v0.1.7`: Fenix46/kstuff-ng-14.xx](https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/v0.1.7) |
| `shadowmountplus.elf` | [drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus/releases); auto-sent 10 seconds after kstuff's relay completes |

`payloads/hello_world.elf` (112,784 bytes, SHA-256
`6a24d47d52cd80c51412e7cbcbb6cbce2754ec609e79558a853f72cc59c520be`) is
committed directly rather than pinned in `payloads.lock.json`.

### nanoDNS

nanoDNS is **not bundled or served** by this build. Upstream `drakmor/nanoDNS`
is a passive on-console DNS proxy that binds UDP/53 (`127.0.0.1`/`::1`),
overrides Sony domains to `0.0.0.0`, and forwards other names to Internet
resolvers.

This offline ESP32 AP already answers DNS at `192.168.4.1`:
`manuals.playstation.net` and `ps5.host` resolve to the board, and everything
else is NXDOMAIN. Pointing the PS5 at `127.0.0.1` would also break the board's
User's Guide redirect, so nanoDNS is dropped from all builds and is not sent by
ElNino or Relapse R2.

### kstuff build details

The bundled `kstuff.elf` is the upstream ElKerninoStuff `v0.1.7` release from
the canonical [`Fenix46/kstuff-ng-14.xx`](https://github.com/Fenix46/kstuff-ng-14.xx)
repository (tag `v0.1.7`, main HEAD `f95aaa9f18df08e31e37b465a405435b8f53e3d8`):

- Release: [Fenix46/kstuff-ng-14.xx `v0.1.7`](https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/v0.1.7)
- Type: `kstuff.elf`, 2,093,736 bytes, SHA-256
  `f5d7b79fa77aea4f26bdd1396c2c3013f3316b9737ade499bba3ec4a121429da`
  (verified against the release's `.sha256` sidecar; upstream also ships
  `repo.json` and an icon)
- `payloads.py` selects `kstuff.elf` directly from the release assets.

Supported FPKG profiles: **14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42**.

- **14.00/14.10**: alias-L2/DMA bootstrap replaces the retired
  WRITE_MEMORY/MP4 far-write path.
- **14.40/14.42**: kernel offset tables, FPKG/MSGBUF profiles and ShellCore
  tables added (14.42 reuses the 14.40 A53/ShellCore layout).
- **Removed in v0.1.3**: legacy pre-14.00 FPKG/A53 bootstrap, WRITE_MEMORY
  backends, old worker blobs and the `FPKG_FW_14_PLUS` switch.

#### v0.1.5 / v0.1.6 / v0.1.7 updates

- **v0.1.5** fixed rest-mode wake kernel panics with an open FPKG game on 14.42
  (upstream #28), generalized the fix across all 14.x (#29; 14.20 reuses the
  14.22 delta, unverified), and fixed legacy PS4 FPKG repeated-mount failures
  (`0x80020060`) with fresh 16-bit fake-key handle generation (#30).
- **v0.1.6** speeds up alias-L2 FPKG installation by polling the DMA reply
  header and coredump idle state (upstream #108 / PR #39), fixes
  `cleanup_resume` profile sync/address base on 14.00 and 14.20 (#38), reuses
  the resident patch on no-mount rest-mode wake, and adds APPSWAP/A53MM settle
  waits, TSS IST placement before IDT repointing, ClearKey unscoped unmount
  cleanup, a trophy launch gate on all 14.xx, and rejected crypto/P3
  diagnostics. It also adds `repo.json` + icon and
  `tests/analyze_kstuff_log.py`.
- **v0.1.7** fixes PS4 DLC/add-on RIF handling (ShellCore signature scan and
  RifMgr result-mapping path, verified on 14.23 with Cuphead + DLC), hardens
  boot and stability (boot sleeps removed, mprotect walk, BearSSL stack
  protector, klogk gating, A53 patch after S3 wake, rest-mode resume fixes and
  PPFS cleanup), and fixes kernel/FPKG/FSELF handling (ASLR disable on
  14.00–14.42, FPKG key generation and 14.20 profile sync, GSBASE/indirect
  syscall/P3, TSS IST/CPU affinity and NPDRM debug-RIF ioctl emulation). CI
  workflows also run on the `dev` branch.

#### v0.1.4 alias-L2 speedups (historical)

- Event-driven race spin stops 300 ms after the A53 coredump event is readable
  (8 s fallback); race phase ~32 s → ~12 s.
- Merged A53 reads/readbacks: L1[1], touched L2 and GET_MMU snapshot in one
  round-trip; exec and dispatch descriptors in one 0x28-byte readback.
- Removed redundant cache-eviction read (~2.9 s saved).
- Timing diagnostics `DIAG RACE`, `DIAG ALIASREAD` and `DIAG INSTALL` are
  written to klog and `/data/kstuff_p3.log`.
- Measured FPKG patch install: ~51.4 s → ~20.2 s across 14.00–14.42
  (contributor: eymenhuda, PR #17). `v0.1.7` builds on these speedups.

14.23 remains the primary hardware-verified target; 14.20, 14.22, 14.40 and
14.42 profiles are supported. ShadowMountPlus 1.7beta14a declares support for
14.00–14.42. kstuff-lite v1.11 only covers 1.00–13.60, and ShadowMountPlus's
kstuff auto-pause sysentvec table stops at 13.20, so auto-pause is unsupported
on 14.x (not launch-blocking).

## No-ShadowMountPlus variant

Every published full release automatically includes a **no-ShadowMountPlus**
variant built from the same commit and payload pins:

- `ps5-host-n16r8-noshadowmount.zip`
- `ps5-host-n16r8-noshadowmount.bin`
- `SHA256SUMS-noshadowmount`

The variant omits `payloads/shadowmountplus.elf` from the staged site, manifest,
package lock and image, and patches the staged ElNino overlay's
`ELNINO_AUTO_PAYLOADS` list to `['kstuff.elf']`. ElNino then auto-sends only
kstuff (the 10-second pause is only inserted between multiple configured
payloads). Its packaged `payloads.lock.json` drops ShadowMountPlus and records
kstuff-only `payload_bytes` (2,093,736), while keeping `static_bytes` and the
ElNino commit.

A variant-only build is available from **Actions → Build ESP32-S3 firmware →
Run workflow** with `variant=noshadowmount` and `publish=false` (publishing a
non-full variant is refused), or locally by adding
`--variant noshadowmount` to `prepare.py`, `package.py` and
`verify_package.py`.

## ElNino integration and staging

The image serves the ElNino chain from the pinned
[BreadJS/elnino](https://github.com/BreadJS/elnino) submodule at commit
`c8f63be` (`c8f63be06bd127b2af18460a9482a6ba1ca77199`). It provides the ElNino
site and its exact upstream `elfldr.elf` under `/elnino/`.

The `c8f63be` update (9 commits after `8f31ebd`) batches beacon telemetry in the
native hot path instead of flushing on every step, hardens fd-table reclaim by
retrying `P12FD_ENTRY_MISS` in-run, reduces WebContent memory pressure by
keeping a rolling `FR_SPRAY_KEEP = 8` font-range spray window instead of all
sprays, and logs an observer-client-missing restart message. It updates the
staged `src/core.js` (adds a CPU-affinity status step), `src/native/boot.fast.js`
(680,111 → 978,998 bytes, including probe debug sections), `src/webkit/arw.js`
and `src/webkit/fontranges-entry.js`; `src/main.js` is unchanged, so the online
Payload Manager suppression anchors still apply. Supported firmwares remain
14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42 (14.40/14.42 support arrived
in `8f31ebd`). Upstream's local Node host helper now also ships `start.sh` and
`certs/localhost.pem` alongside `tools/host.js`; none are staged because the
ESP32 serves the site itself.

Automatic 14.x payload delivery comes from a repo-owned overlay,
`firmware/esp32s3/elnino-overlay/payload-sender.js`, which `prepare.py` stages
as `elnino/src/payload-sender.js` and wires into the staged `src/main.js` after
success. The `elnino/` submodule itself is untouched.

`prepare.py` stages only the ElNino runtime subset:

- **Omitted:** `project-logo.png`, `README.md`, `LICENSE`,
  `payloads/pldmgr_v0.6.6.elf`, `src/native/boot.js`,
  `src/native/boot.original.js`, `src/poc/payload.js`, `tools/host.js`,
  `start.sh` and `certs/localhost.pem`.
- Strips the logo line from `index.html`.
- Patches only the staged `src/main.js` to load and call the overlay sender,
  then `return;` before upstream's pldmgr autoload block.
- Records the submodule commit, hashes of all 29 staged ElNino files (28
  upstream runtime files + overlay), and the explicit `overlay_files` list in
  `elnino.lock.json`.
- Adds the overlay's hash to `build-manifest.json`; `payloads.py` writes the
  same `elnino_commit` into `payloads.lock.json`.

Both lock files are packaged with each release. The release tag ends with
`-elnino-<short-sha>` so the ElNino revision is part of the release identity.

## Publishing a release

Open **Actions → Build ESP32-S3 firmware → Run workflow**:

- Leave both tag fields empty to resolve the newest release of each project
  (including ShadowMountPlus prerelease betas).
- Fill a tag field to pin or roll back that payload.
- Re-running an already-published payload set is a no-op unless **force** is
  checked.

The workflow downloads the assets, builds the full firmware in the ESP-IDF
5.4.2 container, verifies the package, then builds and verifies the
no-ShadowMountPlus variant in the same job. It publishes both asset sets in one
release whose tag names the payload set and ElNino short commit, for example:

`esp32-n16r8-kstuff-ng-v0.1.7-shadowmountplus-1.7beta14a-elnino-c8f63be`

From a checkout you can dispatch the same workflow with `just release`
(requires GitHub CLI `gh`, authenticated or with `GITHUB_TOKEN`/`GH_TOKEN`).
It prints the run URL and waits for completion unless `--no-wait` is passed;
local ESP-IDF is not required.

Pushes to `main` also run **Build ESP32-S3 firmware** automatically. A push
build reads the kstuff and ShadowMountPlus tags from the committed
`payloads/payloads.lock.json`, passes them explicitly to `payloads.py`, and
fails if the downloaded payload metadata or computed release tag drifts from
that lock; it never resolves "newest" upstream releases. It builds both the
full and no-ShadowMountPlus variants, then publishes the computed release tag
only if that tag does not already exist; an existing tag is a notice/no-op
(push never forces or overwrites a release). Pull requests and manual
dispatches with `publish=false` never publish, and `variant=noshadowmount`
still cannot publish. This means merging an automated pin-update PR (or
updating pins manually on `main`) releases the new firmware without a separate
manual dispatch.

### SPIFFS budget

Both upstream payloads plus the committed exploit files, `hello_world.elf`,
site and pruned ElNino files (including the staged payload-sender overlay) must
fit the 12.94 MiB read-only SPIFFS partition. Staging refuses to build past
**70 %** of it.

- Full staged set: **8,316,568 bytes** (~7.93 MiB: 5.49 MiB payloads + 2.44 MiB
  site/exploit/ElNino), 87.6 % of the 70 % budget (61 % of the 12.94 MiB
  partition), with ~1.12 MiB headroom.
- `noshadowmount` variant: **4,648,785 bytes** (~4.43 MiB, 49.0 % of the same
  budget).

## Automated updates and releases

[`check-updates.yml`](.github/workflows/check-updates.yml) runs daily at
**06:17 UTC** and can be started manually from **Actions → Check upstream
updates → Run workflow** (or with
`gh workflow run check-updates.yml --ref main`). It uses the repository's
`GITHUB_TOKEN` with `contents: write`, `pull-requests: write` and
`actions: write`; no PAT or extra secrets are required. The repository's
Actions settings must allow GitHub Actions to create and approve pull requests
for the built-in token to open and merge the update PR.

1. Checkout `main` with the `elnino` submodule and run
   `python3 firmware/esp32s3/tools/check_updates.py` with `GITHUB_TOKEN`.
2. If ElNino, ElKerninoStuff and ShadowMountPlus all report `False`, write a
   notice and step summary and exit without creating a branch, PR or build.
3. If any package reports `True`, advance `elnino` to upstream `main`, run
   `firmware/esp32s3/tools/payloads.py` to pin the newest usable releases in
   `payloads/payloads.lock.json`, re-run `check_updates.py` and assert all
   three are now `False`, then run `bash tools/check.sh`.
4. Commit the tracked pin changes (`payloads/payloads.lock.json` and the
   `elnino` gitlink) to the reusable `automation/upstream-updates` branch, push
   it, and open or update a PR to `main` with the before/after versions and the
   expected release tag.
5. Before merging, wait for the PR's `pull_request` checks when any are
   reported: poll `gh pr checks` for up to 45 seconds to discover them, then
   wait up to 20 minutes for all reported checks to finish. If checks fail or
   time out, the PR stays open, the job fails and no merge or publish happens.
   If no checks appear (for example, `GITHUB_TOKEN`-created PRs may not trigger
   `pull_request` CI), proceed without waiting. `bash tools/check.sh` still ran
   locally before the PR was opened, and the wait also avoids deleting the
   automation branch while a `pull_request` run is starting.
6. Attempt to squash-merge the PR with `GITHUB_TOKEN` only after checks pass
   or none are reported. If merge fails (branch protection, conflict, and so
   on), the PR stays open, the job fails and no publish build is dispatched;
   merging that PR manually as a human triggers the release-on-push path
   instead.
7. After a successful auto-merge, explicitly dispatch **Build ESP32-S3
   firmware** on `main` with `publish=true` and the merged lock tags pinned,
   because PRs/commits created with `GITHUB_TOKEN` do not trigger `pull_request`
   or `push` workflows. The dispatched run builds both variants and publishes
   once for the computed tag.

The updater is idempotent: a day with no upstream updates does nothing, and a
build whose release tag already exists no-ops at the publish step without
creating a duplicate release. README/version tables may lag automated pin
bumps; `payloads/payloads.lock.json` and the GitHub release notes are
authoritative.

Manual local equivalents remain available through `just`:
`just check-updates` reports availability, `just update` advances the `elnino`
working tree and refreshes the payload lock/ELFs without committing,
`just check` runs `bash tools/check.sh`, and `just release` dispatches the
manual publish workflow.

## Developer tasks with just

The root [`justfile`](justfile) provides common commands with
[`just`](https://github.com/casey/just). `just` is optional: `bash tools/check.sh`
and CI remain standalone and do not require it. Install it with your package
manager or `cargo install just` (the dev/agent host has `just 1.58.0` at
`~/.cargo/bin/just`). Run `just` or `just --list` from the repository root.

| Recipe | What it does |
| --- | --- |
| `just` / `just default` | List recipes. |
| `just check` | Run `bash tools/check.sh` (C tests, Python syntax and unit tests). |
| `just check-updates` | Report newer upstream ElNino/ElKerninoStuff/ShadowMountPlus updates as three `<Package>: True/False` lines. |
| `just payloads [args]` | Refresh bundled payload ELFs and `payloads/payloads.lock.json` via `payloads.py`; optional tag flags are passed through. |
| `just update` | Advance the `elnino` submodule to upstream `main` and refresh payload pins in the working tree (no commit/push). |
| `just build [variant]` | Run `check`, refresh payloads, `prepare.py`, ESP-IDF target/build, `package.py` and `verify_package.py` for `full` (default) or `noshadowmount`. |
| `just release [kstuff] [shadowmountplus] [force] [--no-wait]` | Dispatch **Build ESP32-S3 firmware** with `publish=true` via `gh`/`GITHUB_TOKEN`, print the run URL and wait unless `--no-wait` is given. No local ESP-IDF needed; CI publishes both variants atomically. |
| `just clean` | Remove local build, staging, dist and generated lock artifacts. |
| `just flash [port] [baud]` | Flash `firmware/esp32s3/dist` using its bundled `flash.py` (defaults `/dev/ttyACM0`, `460800`). |

`just build` requires the ESP-IDF v5.4.2 environment: either `idf.py` on `PATH`
or `IDF_PATH` pointing at an ESP-IDF checkout with `export.sh`. It fails with a
clear error when the toolchain is unavailable rather than skipping the build.
Both `check-updates` and `payloads`/`update` use `GITHUB_TOKEN` or `GH_TOKEN`
when set, fall back to `gh auth token` if `gh` is available, and otherwise use
the unauthenticated public GitHub API.

### Checking for upstream updates

`just check-updates` prints exactly three lines on stdout (diagnostics go to
stderr; API, network or lock errors exit nonzero instead of reporting `False`):

```text
ElNino: False
ElKerninoStuff: False
ShadowMountPlus: False
```

- **ElNino** compares `elnino_commit` in `payloads/payloads.lock.json` (falling
  back to the `elnino` submodule gitlink) with the latest `BreadJS/elnino`
  `main` commit. `True` means the hashes differ.
- **ElKerninoStuff** compares the locked `kstuff.elf` tag with the newest usable
  stable release of `Fenix46/kstuff-ng-14.xx`, using the same SPECS, asset
  checks and release policy as `payloads.py`.
- **ShadowMountPlus** compares the locked `shadowmountplus.elf` tag with the
  newest usable release of `drakmor/ShadowMountPlus`, including
  prerelease/beta releases and ordered by publish time (not tag or
  stable-first sorting), skipping drafts and asset-less releases.

This is the expected result on current `main`: ElNino `c8f63be`,
ShadowMountPlus `1.7beta14a` and kstuff `v0.1.7` are packaged and match the
newest allowed upstream releases, so all three report `False`. When a report
shows `True`, refresh the pins after reviewing it:

```bash
just check-updates
just update             # advance elnino submodule + payload lock/ELFs in worktree
bash tools/check.sh
just build              # optional local full build (use "just build noshadowmount" too)
git add elnino payloads/payloads.lock.json
git commit -m "Update upstream pins"
```

`just update` never commits, pushes or publishes. When all packaged pins match
the newest allowed upstream releases, `just check-updates` reports `False` for
all three packages.

## Updating ElNino (new firmware support)

When [BreadJS/elnino](https://github.com/BreadJS/elnino) ships support for a new
PS5 firmware (for example 14.30):

1. **Bump the submodule** and commit the updated `elnino` gitlink:

   ```bash
   git -C elnino fetch origin
   git -C elnino checkout <upstream-commit-or-tag>
   # or take upstream's default branch:
   # git submodule update --remote elnino

   git add elnino
   git commit -m "Bump ElNino to <short-sha>"
   ```

   Staging regenerates `elnino.lock.json` and `payloads.py` writes the same
   commit as `elnino_commit` in `payloads.lock.json`. The release tag then ends
   with `-elnino-<short-sha>`.

2. **Update the supported firmware docs.** Compare `elnino/README.md` and
   `elnino/src/firmware/supported.js` with `README.md`,
   `firmware/esp32s3/README.md` and `firmware/esp32s3/FLASHING.md`. Add a
   version only after upstream marks it supported (for example 14.30); do not
   advertise work-in-progress versions. The root page already sends every 14.x
   console to `/elnino/`, and ElNino's `SUPPORTED_FIRMWARES` gates its own page,
   so normally no router or host code change is needed.

3. **Validate locally:**

   ```bash
   bash tools/check.sh
   cd firmware/esp32s3
   python3 tools/prepare.py   # run python3 tools/payloads.py first if payloads are missing
   ```

   `prepare.py` prints the staged file count, byte size and percentage of the
   budget. If upstream added or removed staged runtime files, review its ElNino
   selection and exclusions (`elnino_sources`, logo strip, `main.js` overlay
   anchors including the upstream pldmgr autoload anchor, and
   `ELNINO_EXCLUDED_JS`) and the regenerated `elnino.lock.json`. Package
   verification checks hash agreement plus required/excluded ElNino paths
   (including the payload-sender overlay); update those lists if the runtime
   layout changes intentionally.

4. **Push a PR, publish, and flash.** The PR CI builds and verifies the image
   without publishing. After merge to `main`, the push automatically builds and
   publishes a release when the computed tag does not exist yet. The release
   automatically contains both the full image and the no-ShadowMountPlus
   variant. You can also dispatch **Actions → Build ESP32-S3 firmware → Run
   workflow** manually (leave tag fields empty for newest releases, fill one to
   pin/roll back, or use `force` to rebuild an existing tag). Download the ZIP
   or `.bin` and flash as described in
   [FLASHING.md](firmware/esp32s3/FLASHING.md).

## Troubleshooting and source build

From a computer joined to `PS5-Host`, open `http://192.168.4.1/status` or run:

```powershell
nslookup manuals.playstation.net 192.168.4.1
curl.exe -k https://192.168.4.1/
```

- DNS should return `192.168.4.1`.
- If the hotspot is absent, press RESET without holding BOOT and check USB
  power.
- Serial logs use the native USB Serial/JTAG connection at 115200 baud.

### Source build

Clone the repository with its submodule; the firmware uses the root `src`,
`offsets`, `payloads` and `elnino` folders:

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
# or, in an existing clone:
git submodule update --init --recursive
```

Run `bash tools/check.sh` from the repository root before building (DNS parser
test, Python syntax checks and Python unit tests). Run
`python firmware/esp32s3/tools/payloads.py` once to download bundled payloads
before the first local build. Add `--variant noshadowmount` to `prepare.py`,
`package.py` and `verify_package.py` for the optional no-ShadowMountPlus image
(the default `full` variant includes ShadowMountPlus). With ESP-IDF 5.4.2
sourced, `just build [full|noshadowmount]` runs the whole local sequence
(`check`, payloads, stage, build, package, verify).

See the [full flashing guide](firmware/esp32s3/FLASHING.md) and
[ESP-IDF source-build instructions](firmware/esp32s3/README.md) for staging,
pruning and packaging details.

## Credits and license

This repository packages the Relapse exploit for ESP32 hosting. Original
project: [ntfargo/Relapse-Exploit](https://github.com/ntfargo/Relapse-Exploit).
It also bundles ElNino from [BreadJS/elnino](https://github.com/BreadJS/elnino),
by BreadJS, Ascend and GK1899.

See [LICENSE](LICENSE).

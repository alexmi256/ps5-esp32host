# PS5 ESP32 Host — Relapse and ElNino

**Supported firmware:**

- **Relapse:** 7.00 through 13.60
- **ElNino:** 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42

A standalone Wi-Fi host for the **Relapse** and **ElNino** PS5 exploit chains,
built for the **ESP32-S3-WROOM-1 N16R8 (16 MB flash, 8 MB octal PSRAM)**. The
ESP32 serves both exploit sites and their payload files; the exploit itself runs
on the PS5.

The homepage inspects the PS5 browser's user agent and automatically redirects
any **14.x** console to `/elnino/`. Relapse serves **7.00 through 13.60**;
ElNino supports **14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42**. Other 14.x versions
land on ElNino's unsupported page.

ElNino comes from [BreadJS/elnino](https://github.com/BreadJS/elnino) by
BreadJS, Ascend and GK1899, and is pinned in this repository as a git
submodule (`elnino/`, declared in `.gitmodules`). The exact upstream commit is
recorded in the build's `elnino.lock.json` and `payloads.lock.json` and in the
release tag, which ends with `-elnino-<short-sha>`.

**ElNino payload delivery is automatic (new/experimental):** after the ElNino
chain succeeds, the repo-owned overlay sender waits 15 seconds for `elfldr` and
the console to settle, then makes same-origin requests to the board:
`/send-payloads?file=kstuff.elf`, polls `/relay-status` until that relay is
`done` or `error` (elfldr download/spawn complete), pauses 10 seconds, then
requests `/send-payloads?file=shadowmountplus.elf` and polls its status too.
`hello_world.elf` stays bundled for manual diagnostics only, and nanoDNS is not
bundled or sent. The staged build suppresses upstream ElNino's online Payload
Manager auto-load (a top-level navigation to `raw.githubusercontent.com`, which
is unreachable on this offline AP and would navigate away from the relay page);
the pldmgr ELF is not bundled. For each request the board issues elfldr's HTTP
loader request `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the
console's DHCP IP on port 9021. The page no longer performs post-boot console
network calls: those native syscall/arena calls were removed after they
triggered CE-108262-9. The bundled `kstuff.elf` is a custom build of
ElKerninoStuff `v0.1.4` published by the `alexmi256/kstuff-ng-14.23` fork as
`v0.1.4-151f3d3`, built from upstream `Fenix46/kstuff-ng-14.xx` (renamed from
`kstuff-ng-14.23`) main `151f3d3` four commits after `v0.1.4`; upstream has not
tagged `v0.1.5` yet and the version notification stays `0.1.4`. It supports
FPKG profiles for 14.00, 14.10, 14.20,
14.22, 14.23, 14.40 and 14.42, using alias-L2/DMA bootstrap support for
14.00/14.10 instead of the retired WRITE_MEMORY/MP4 far-write path, and
includes 14.40/14.42 kernel offset tables, FPKG/MSGBUF profiles and ShellCore
tables; the legacy pre-14.00 bootstrap and the `FPKG_FW_14_PLUS` switch were
removed in v0.1.3. `v0.1.4` speeds up alias-L2 installation: the race spin is
now event-driven and stops 300 ms after the A53 coredump event is readable
(8 s fallback; race ~32 s → ~12 s), A53 reads/readbacks are merged
(L1[1]/touched L2/GET_MMU snapshot in one round-trip and exec+dispatch
descriptors in one 0x28-byte readback), a redundant cache-eviction read is
removed (~2.9 s), and `DIAG RACE`, `DIAG ALIASREAD` and `DIAG INSTALL` timing
diagnostics are logged to klog and `/data/kstuff_p3.log` (measured FPKG patch
install ~51.4 s → ~20.2 s across 14.00–14.42; contributor eymenhuda PR #17).
14.23 remains the primary hardware-verified target while the
14.20/14.22/14.40/14.42 profiles are supported. ShadowMountPlus 1.7beta14a
declares support for 14.00–14.42. The sender is new and still needs validation
on a real 14.x console. The committed `hello_world.elf` test payload is built
from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0) and sends a
`Hello, world!` system notification. ElNino runs its own chain; the Relapse R2
payload flow below does not apply to 14.x consoles.

## Download and flash

Ready-to-flash images are published on the
[Releases page](https://github.com/alexmi256/ps5-esp32host/releases). Every
release names the PS5 payload versions it bundles and ships:

| Asset | Use |
| --- | --- |
| `ps5-host-n16r8.zip` | Extract on Windows and run `py flash.py --port COM5` (recommended) |
| `ps5-host-n16r8.bin` | Complete 16 MB image for `esptool`/ESP-IDF at offset `0x0` |
| `SHA256SUMS` | `sha256sum -c SHA256SUMS` for the image |
| `payloads.lock.json` | Exact upstream releases and ElNino commit baked into that build |
| `elnino.lock.json` | ElNino commit and hashes of its staged runtime files |
| `ps5-host-n16r8-noshadowmount.zip` | No-ShadowMountPlus variant package (extract and run `py flash.py --port COM5`) |
| `ps5-host-n16r8-noshadowmount.bin` | Complete 16 MB no-ShadowMountPlus image at offset `0x0` |
| `SHA256SUMS-noshadowmount` | `sha256sum -c SHA256SUMS-noshadowmount` for the variant image and zip |

1. Download `ps5-host-n16r8.zip` from the newest release and extract it on your
   Windows computer.
2. Install Python 3 if needed. Connect the board with a USB **data** cable,
   preferably through its UART connector.
3. Find the COM port in **Device Manager → Ports (COM & LPT)**.
4. Open PowerShell inside the extracted folder and run:

   ```powershell
   py -m pip install "esptool>=4.8,<5"
   py flash.py --port COM5
   ```

   Replace `COM5` with your port. The script checks the image checksum and
   detected 16 MB flash before replacing the board's firmware and web files.
5. After flashing, press **RESET** and keep the board powered by USB.

If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, then retry.
For transfer errors, run `py flash.py --port COM5 --baud 115200`.
Do not use this firmware on other ESP32 variants or different flash/PSRAM layouts.

## Successful flash

![Successful ESP32-S3 firmware write and verification](firmware/esp32s3/docs/flash-success.png)

The supplied screenshot shows an ESP32-S3 with 8 MB PSRAM and 16 MB flash.
It wrote the complete 16,777,216-byte image at `0x00000000`, then reported
**Hash of data verified** and **Flash complete**. Your port and transfer time
may differ. This confirms a physical-board flash, not end-to-end PS5 testing.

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

Open **User's Guide** on the PS5. Proceed past the local certificate prompt if
one is offered. If automatic DNS does not work, use `192.168.4.1` as primary DNS.
The hotspot has no Internet connection, so an Internet/PSN test can fail while
local hosting works.

On Relapse firmware (7.00–13.60), after the exploit starts the ELF loader,
press **R2** to send:

1. `kstuff.elf`
2. `shadowmountplus.elf`

On ElNino firmware (14.00, 14.10, 14.20, 14.22, 14.23, 14.40 or 14.42), the console is
redirected to `/elnino/` and the ElNino chain runs automatically. After
"Jailbreak complete", the staged overlay sender waits 15 seconds for `elfldr`
and the console to settle, then fetches `/send-payloads?file=kstuff.elf`
(ElKerninoStuff 0.1.4) from the board. The board relays the file to elfldr, and
the page polls `GET /relay-status?file=kstuff.elf` until the job reports `done`
or `error` (elfldr download/spawn complete), waits 10 seconds, and then fetches
`/send-payloads?file=shadowmountplus.elf` and polls its relay status for
confirmation. `hello_world.elf` remains bundled for manual diagnostic use only;
manual `/send-payloads?file=<name>` still works for any allowlisted payload. The
staged build also suppresses upstream ElNino's online Payload Manager auto-load
so the offline page stays alive and keeps using the board relay; the pldmgr ELF
is not bundled. For each request the board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021, which downloads the payload from `192.168.4.1` and spawns it. The overlay
performs no post-boot native syscall or arena calls; that path was removed
after it caused CE-108262-9. `/send-payloads?file=<name>` can also be called
manually for diagnostics: the query parser accepts percent-encoded values and
ignores extra parameters, enforces the exact bundled filename allowlist, and
relays to the requesting IPv4 peer or, if that cannot be determined, the last
DHCP-assigned station IP. `GET /relay-status` returns JSON with `file`, `state`
(`idle`/`running`/`done`/`error`), `connected`, elfldr HTTP `status`, drained
`bytes` and `detail`, and returns 200 with state `idle` before the first job.
`/send-payloads` returns HTTP 409 when another relay is already running, and
error responses include their reason in the body, which the overlay logs on
failure. nanoDNS is not bundled or sent. Payload ELFs under `/payloads/` are served with an explicit
`Content-Length` from a PSRAM buffer because elfldr's HTTP URI client requires
`Content-Length` (chunked responses fail silently in elfldr); this is the fix
after the no-op relay test where the board queued the payload but nothing ran
on the console. Site assets remain chunked. This automatic sender is new and experimental, and
needs a real-console run. The firmware ranges describe exploit support;
individual payload compatibility and exploit stability can vary. Hosting the
page does not guarantee a successful exploit run. Reload or reboot the console
if the exploit stalls or crashes.

## What runs on the board

- WPA2 Wi-Fi access point with built-in DHCP for automatic IP configuration.
- Local DNS resolving `manuals.playstation.net` and `ps5.host` to the board.
- HTTP on port 80 and HTTPS on port 443, with User's Guide paths redirected to
  the local homepage.
- Read-only web files and ELF payloads stored in flash.

No Raspberry Pi, Docker, or computer web server is required after flashing.
There is no payload upload UI or over-the-air updater; the payload set is baked
into the image, so a new payload version means a new release and a reflash.

## Bundled PS5 payloads

The upstream console-side payloads are not vendored by hand:
`firmware/esp32s3/tools/payloads.py` downloads them from their upstream
releases and pins tag, size and SHA-256 in
[`payloads/payloads.lock.json`](payloads/payloads.lock.json).

| Bundled file | Source |
| --- | --- |
| `hello_world.elf` | Committed test payload built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0); sends a `Hello, world!` system notification; bundled for manual diagnostics only |
| `kstuff.elf` | [ElKerninoStuff custom build: alexmi256/kstuff-ng-14.23 `v0.1.4-151f3d3`](https://github.com/alexmi256/kstuff-ng-14.23/releases/tag/v0.1.4-151f3d3) (upstream Fenix46/kstuff-ng-14.xx main `151f3d3`) |
| `shadowmountplus.elf` | [drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus/releases); auto-sent 10 seconds after kstuff's relay completes |

nanoDNS is not bundled or served by this build. Upstream `drakmor/nanoDNS` is a
passive on-console DNS proxy that binds UDP/53 on the console (default
`127.0.0.1`/`::1`), overrides Sony domains to `0.0.0.0`, and forwards other
names to upstream Internet resolvers. This offline ESP32 AP already answers DNS
at `192.168.4.1`: `manuals.playstation.net` and `ps5.host` resolve to the board
and everything else is NXDOMAIN with no upstream. Pointing the PS5 at
`127.0.0.1` would also break the board's User's Guide redirect, so nanoDNS is
dropped from all future builds and is not sent by ElNino or Relapse R2. Its
release notes list PS5 1.00–14.23, but it is still not needed by this offline
host.

`payloads/hello_world.elf` (112,784 bytes, SHA-256
`6a24d47d52cd80c51412e7cbcbb6cbce2754ec609e79558a853f72cc59c520be`) is
committed directly rather than pinned in `payloads.lock.json`; it stays bundled
for manual diagnostic payload-loading tests and is not auto-sent.

The standard (`full`) release and build include ShadowMountPlus. Every
published full release also automatically includes the **no-ShadowMountPlus**
variant built from the same commit and payload pins as
`ps5-host-n16r8-noshadowmount.zip`, `ps5-host-n16r8-noshadowmount.bin` and
`SHA256SUMS-noshadowmount`, with its own generated release-notes section. The
variant (`variant=noshadowmount`) omits `payloads/shadowmountplus.elf` from the
staged site, manifest, package lock and image, and patches the staged ElNino
overlay's `ELNINO_AUTO_PAYLOADS` list to `['kstuff.elf']`, so ElNino auto-sends
only kstuff (the 10-second pause is only inserted between multiple configured
payloads). No manual `gh release upload` is needed. A variant-only build remains
available from **Actions → Build ESP32-S3 firmware → Run workflow** with
`variant=noshadowmount` and `publish=false` (publishing a non-full variant is
refused), or locally by adding `--variant noshadowmount` to `prepare.py`,
`package.py` and `verify_package.py`. Its packaged `payloads.lock.json` drops
the ShadowMountPlus entry and records kstuff-only `payload_bytes` (2,031,528),
while keeping `static_bytes` and the ElNino commit.

The bundled `kstuff.elf` is a custom build of ElKerninoStuff `v0.1.4`
published from the fork
[`alexmi256/kstuff-ng-14.23`](https://github.com/alexmi256/kstuff-ng-14.23/releases/tag/v0.1.4-151f3d3)
as tag `v0.1.4-151f3d3` (2,031,528 bytes, SHA-256
`e9c6b7a003f4b15165b4c7c16c20e4238f89e7c2864f5e97cbca413a40a91cd6`),
resolved directly from the fork release asset with its `.sha256` sidecar.
It is built from upstream
[`Fenix46/kstuff-ng-14.xx`](https://github.com/Fenix46/kstuff-ng-14.xx)
main `151f3d3dacea660a3108052bd843d3630b27eae0` (4 commits after upstream
`v0.1.4` tag `475ef35`) because upstream has not tagged `v0.1.5` yet. The
upstream repo was renamed from `Fenix46/kstuff-ng-14.23` to
`Fenix46/kstuff-ng-14.xx`; the fork repo and release retain the legacy
`kstuff-ng-14.23` name. Those extra commits merge PR #13 (properly size
`shared_area` for `KSTUFF_KELF_NO_TF` without P2/P3) and PR #21 (ignore P3
watchdog timestamps newer than now; P3 watchdog underflow fix); the payload
version notification remains `0.1.4`. It supports FPKG profiles for 14.00,
14.10, 14.20, 14.22, 14.23, 14.40 and 14.42.

### kstuff v0.1.4 alias-L2 FPKG support

ElKerninoStuff `v0.1.4` (upstream `Fenix46/kstuff-ng-14.xx`, formerly
`kstuff-ng-14.23`) supports FPKG profiles for
14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42. Its PS5 14.00/14.10
alias-L2 FPKG support uses the DMA/alias-L2 bootstrap instead of the retired
WRITE_MEMORY/MP4 far-write path (A53/MSGBUF verified and the 14.10 kernel table
verified), and it includes 14.40/14.42 kernel offset tables, FPKG/MSGBUF
profiles and ShellCore tables (14.42 reuses the 14.40 A53/ShellCore layout).
The legacy pre-14.00 FPKG/A53 bootstrap, WRITE_MEMORY/far-write backends,
old worker blobs and the `FPKG_FW_14_PLUS` switch were removed in v0.1.3. This
image uses the fork's custom `v0.1.4-151f3d3` build of upstream main `151f3d3`
(4 commits after `v0.1.4`; PR #13 properly sizes `shared_area` for
`KSTUFF_KELF_NO_TF` without P2/P3 and PR #21 ignores P3 watchdog timestamps
newer than now, fixing the P3 watchdog underflow), not the upstream `v0.1.4`
release asset directly; upstream has not tagged `v0.1.5` yet and the version
notification remains `0.1.4`.

`v0.1.4` speeds up alias-L2 FPKG installation with an event-driven race spin
that stops 300 ms after the A53 coredump event is readable (8 s fallback; race
~32 s → ~12 s), merged A53 reads/readbacks (L1[1]/touched L2/GET_MMU snapshot
in one round-trip; exec and dispatch descriptors in a single 0x28-byte
readback), and removal of a redundant cache-eviction read (~2.9 s). Timing
diagnostics `DIAG RACE`, `DIAG ALIASREAD` and `DIAG INSTALL` are written to
klog and `/data/kstuff_p3.log`; measured FPKG patch install is ~20.2 s
(down from ~51.4 s) across the 14.00–14.42 profiles listed as tested
(contributor: eymenhuda PR #17). 14.23 remains the primary hardware-verified
target; 14.20, 14.22, 14.40 and 14.42 profiles are supported. Also note
kstuff-lite v1.11 only declares support for 1.00–13.60, and ShadowMountPlus's
kstuff auto-pause sysentvec table stops at 13.20, so auto-pause is unsupported
on 14.x (non-launch-blocking).

The image also serves the ElNino chain from the pinned
[BreadJS/elnino](https://github.com/BreadJS/elnino) submodule at commit
`8f31ebd` (bumped from `eb72762`). It provides the ElNino site and its exact
upstream `elfldr.elf` (rebuilt upstream) under `/elnino/`. This upstream update
adds PS5 14.40/14.42 support: new `src/firmware/offsets/14.40.js`,
`14.42.js`, `src/firmware/calibration/14.40.js` and `14.42.js`, plus updated
`supported.js`, `boot.fast.js`, `arw.js` and `fontranges-entry.js`; all four new
firmware files are staged. Automatic 14.x payload delivery comes
from a repo-owned overlay, `firmware/esp32s3/elnino-overlay/payload-sender.js`,
which `prepare.py` stages as `elnino/src/payload-sender.js` and wires into the
staged `src/main.js` after success; the `elnino/` submodule itself is left
untouched. The staged patch also adds a `return;` after our sender call to
suppress upstream ElNino's online Payload Manager auto-load (a top-level
navigation to `raw.githubusercontent.com`), because this offline host uses its
own board relay and keeps the page alive; the upstream `README.md`, `LICENSE`,
`tools/host.js` and `payloads/pldmgr_v0.6.6.elf` are not staged. The restored auto-send sequence
waits 15 seconds after success for `elfldr` and the console to settle, then
fetches `/send-payloads?file=kstuff.elf` (ElKerninoStuff 0.1.4) from the board
and polls `GET /relay-status?file=kstuff.elf` until the relay reports `done` or
`error` (elfldr download/spawn complete); only then does it pause 10 seconds and
fetch `/send-payloads?file=shadowmountplus.elf`, polling that relay status too.
`hello_world.elf` stays bundled for manual diagnostics only. The board relays
each file by sending elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's DHCP IP
on port 9021; `pipe=0` keeps the spawned payload from inheriting elfldr's
client connection. Post-boot native syscall/arena code was removed from the
overlay after CE-108262-9. The `/send-payloads?file=<name>` endpoint is also
available for manual/diagnostic use; it accepts percent-encoded filenames and
extra query parameters, enforces the exact allowlist, falls back from the
requesting peer to the last DHCP-assigned station IP, returns HTTP 409 while
another relay is running, and returns the specific error reason in the 400/500
response body. `/relay-status` exposes diagnostics for the current job (state,
connected flag, HTTP status, drained bytes and error detail) and is 200 with
state `idle` before any job.

`prepare.py` stages only the ElNino runtime subset: it omits
`project-logo.png`, `README.md`, `LICENSE`, `payloads/pldmgr_v0.6.6.elf`, the
debug boot duplicates `src/native/boot.js` and `src/native/boot.original.js`,
and `src/poc/payload.js`, strips the logo line from `index.html`, and patches
only the staged `src/main.js` to load and call the overlay sender and then
return before upstream's pldmgr autoload block. It records the submodule
commit, hashes of all 29 staged ElNino files (28 upstream runtime files plus the
overlay), and the explicit `overlay_files` list in `elnino.lock.json`; the
overlay file itself is also listed with its hash in `build-manifest.json`, and
`payloads.py` writes the same `elnino_commit` into `payloads.lock.json`. Both
lock files are packaged with each release. The release tag now ends in
`-elnino-<short-sha>` so the ElNino revision is part of the release identity.

To publish an image with the newest of each, open **Actions → Build ESP32-S3
firmware → Run workflow** and leave the two tag fields empty. The run resolves
the newest release of each project (including ShadowMountPlus prerelease
betas), downloads the ELF or release archive assets, builds the full firmware in
the ESP-IDF 5.4.2 container, verifies the package, then builds and verifies the
no-ShadowMountPlus variant in the same job and publishes both sets of assets in
one release whose tag names the payload set and the ElNino short commit (for
example `esp32-n16r8-kstuff-ng-v0.1.4-151f3d3-shadowmountplus-1.7beta14a-elnino-8f31ebd`).
Filling a tag field pins or rolls back that one payload; re-running an already
published payload set is a no-op unless **force** is checked.

Both upstream payloads plus the committed exploit files, `hello_world.elf`,
site and pruned ElNino files (including the staged payload-sender overlay) must
fit the 12.94 MiB read-only SPIFFS partition. Staging refuses to build past
70 % of it, and the combined full staged set currently uses 7,954,690 bytes
(about 7.59 MiB: 5.44 MiB of upstream payloads, plus 2.15 MiB of committed site,
exploit, hello_world and ElNino files; 83.8 % of that 70 % budget), leaving
roughly 1.47 MiB under the budget before a layout change is needed. The
`noshadowmount` variant drops `shadowmountplus.elf` and shortens the staged
overlay line, using 4,286,907 bytes (about 4.09 MiB, 45.1 % of the same
budget).

## Updating ElNino (new firmware support)

When [BreadJS/elnino](https://github.com/BreadJS/elnino) ships support for a new PS5 firmware (for example 14.30), update the submodule pin, the supported-version docs, and then publish a new image:

1. **Bump the submodule.** Fetch upstream and check out the new commit, or track upstream's default branch, then commit the updated `elnino` gitlink in this repository:

   ```bash
   git -C elnino fetch origin
   git -C elnino checkout <upstream-commit-or-tag>
   # or, to take upstream's default branch:
   # git submodule update --remote elnino

   git add elnino
   git commit -m "Bump ElNino to <short-sha>"
   ```

   Staging regenerates `elnino.lock.json` with the new commit and staged file hashes, and `payloads.py` writes the same commit as `elnino_commit` in `payloads/payloads.lock.json`. The published release tag therefore ends with the new `-elnino-<short-sha>`.

2. **Update the supported firmware docs.** Compare `elnino/README.md` and `elnino/src/firmware/supported.js` with the current statements in `README.md`, `firmware/esp32s3/README.md` and `firmware/esp32s3/FLASHING.md`. Once upstream marks a version supported (for example 14.30), add it to those three files; do **not** advertise versions upstream still marks work-in-progress. The root page already sends every 14.x console to `/elnino/`, and ElNino's `SUPPORTED_FIRMWARES` list gates its own page, so no router or host code change is normally needed.

3. **Validate locally.** Run the check gate and stage the site to confirm the pruned ElNino files still fit the 70 % SPIFFS budget:

   ```bash
   bash tools/check.sh
   cd firmware/esp32s3
   python3 tools/prepare.py   # run python3 tools/payloads.py first if payloads are missing
   ```

   `prepare.py` prints the staged file count, byte size and percentage of the budget. If upstream added or removed staged runtime files, review its ElNino selection and exclusions (`elnino_sources`, the logo line strip, the `main.js` overlay anchors including the upstream pldmgr autoload anchor, and `ELNINO_EXCLUDED_JS`) and the regenerated `elnino.lock.json`. Package verification checks hash agreement plus required and excluded ElNino paths (including the payload-sender overlay), so update those lists if the runtime layout changes intentionally.

4. **Push a PR, publish, and flash.** Push the submodule bump and doc updates on a PR; CI builds and verifies the image and uploads a workflow artifact without publishing. After merge, run **Actions → Build ESP32-S3 firmware → Run workflow**, leaving the payload tag fields empty to resolve the newest payload releases (including ShadowMountPlus prerelease betas, or fill one in to pin/roll back a payload). The resulting release tag includes the new ElNino short SHA, and the release automatically contains both the full image and the no-ShadowMountPlus variant. Download the release ZIP or `.bin` and flash it as described in [FLASHING.md](firmware/esp32s3/FLASHING.md).

ElNino 14.x payload delivery is automatic and experimental: the staged overlay
sender waits 15 seconds after success for `elfldr` and the console to settle,
fetches `/send-payloads?file=kstuff.elf` (ElKerninoStuff 0.1.4), polls
`/relay-status` until that relay reports `done` or `error`, pauses 10 seconds,
then fetches `/send-payloads?file=shadowmountplus.elf` and polls its status too.
`hello_world.elf` stays bundled for manual diagnostic use only. The staged build
suppresses upstream ElNino's online Payload Manager auto-load so the page stays
on the board relay; pldmgr is not bundled. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. Post-boot native syscall/arena calls were removed after CE-108262-9;
`/send-payloads` and `/relay-status` are also usable manually for diagnostics
(`/send-payloads` returns 409 if a relay is busy). ShadowMountPlus 1.7beta14a
declares support for 14.00–14.42, and the committed `hello_world.elf` test
payload comes from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0). Validate
the sender on a real 14.x console.

## Troubleshooting and source build

From a computer joined to `PS5-Host`, open `http://192.168.4.1/status` or run:

```powershell
nslookup manuals.playstation.net 192.168.4.1
curl.exe -k https://192.168.4.1/
```

DNS should return `192.168.4.1`. If the hotspot is absent, press RESET without
holding BOOT and check USB power. Serial logs use the native USB Serial/JTAG
connection at 115200 baud.

See the [full flashing guide](firmware/esp32s3/FLASHING.md) and
[ESP-IDF source-build instructions](firmware/esp32s3/README.md).
Clone the whole repository with its submodule to build; the firmware uses the
root `src`, `offsets`, `payloads` and `elnino` folders:

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
# or, in an existing clone:
git submodule update --init --recursive
```

Run `bash tools/check.sh` from the repository root before building. The check
runs the DNS parser test, Python syntax checks and Python unit tests. Run
`python firmware/esp32s3/tools/payloads.py` once to download the bundled
payloads before the first local build. Add `--variant noshadowmount` to
`prepare.py`, `package.py` and `verify_package.py` for the optional
no-ShadowMountPlus image (the default `full` variant includes ShadowMountPlus).
See the [ESP-IDF source-build instructions](firmware/esp32s3/README.md)
for staging, pruning and packaging details.

This repository packages the Relapse exploit for ESP32 hosting. Original project:
[ntfargo/Relapse-Exploit](https://github.com/ntfargo/Relapse-Exploit).
It also bundles ElNino from [BreadJS/elnino](https://github.com/BreadJS/elnino),
by BreadJS, Ascend and GK1899.
See [LICENSE](LICENSE).

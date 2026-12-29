# Flash and connect

Target: ESP32-S3-WROOM-1 **N16R8** (16 MB QSPI flash, 8 MB octal PSRAM).
Do not use this image on an ESP8266, ordinary ESP32, C3, or S3 with a different
flash/PSRAM arrangement. This is a standalone offline host, not Linux.

This is the dual-chain image. It serves **Relapse** for PS5 firmware **7.00
through 13.60** and **ElNino** for **14.00, 14.10, 14.20, 14.22, 14.23, 14.40
and 14.42** (from [BreadJS/elnino](https://github.com/BreadJS/elnino) by BreadJS, Ascend
and GK1899, pinned as a git submodule). The homepage routes any **14.x** console
automatically to `/elnino/`. Other 14.x versions land on ElNino's unsupported
page. On ElNino, 14.x payload delivery is automatic (new/experimental): after
the chain succeeds, a repo-owned overlay sender waits 15 seconds for `elfldr`
and the console to settle, then fetches same-origin
`/send-payloads?file=kstuff.elf` from the board, polls `/relay-status` until that
relay reports `done` or `error` (elfldr download/spawn complete), pauses 10
seconds, and then fetches `/send-payloads?file=shadowmountplus.elf`, polling its
relay status too. `hello_world.elf` stays bundled for manual diagnostics only;
manual `/send-payloads?file=...` still works. The staged build suppresses
upstream ElNino's online Payload Manager auto-load (a top-level navigation to
`raw.githubusercontent.com` that is unreachable on this offline AP and would
navigate away from the relay page); the pldmgr ELF is not staged. The board
relays each request by sending elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021; post-boot native syscall/arena calls were removed from the page after
CE-108262-9. `/send-payloads?file=<name>` is also available for
manual/diagnostic use: it accepts percent-encoded names and extra query
parameters, enforces the exact payload allowlist, returns HTTP 409 while
another relay is running, falls back from the requesting peer to the last
DHCP-assigned station IP, and returns the failure reason in 400/500 response
bodies. `/relay-status` returns JSON diagnostics for the current job (`file`,
`state`, `connected`, elfldr HTTP `status`, drained `bytes`, `detail`) and
returns 200 with state `idle` before any job. The bundled `kstuff.elf` is the upstream
ElKerninoStuff `v0.1.7` release from the canonical `Fenix46/kstuff-ng-14.xx`
repository (tag `v0.1.7`, main HEAD
`f95aaa9f18df08e31e37b465a405435b8f53e3d8`). It supports FPKG profiles
for 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42, using alias-L2/DMA
bootstrap support for 14.00/14.10 instead of the retired WRITE_MEMORY/MP4
far-write path, and includes 14.40/14.42 kernel offset tables, FPKG/MSGBUF
profiles and ShellCore tables; the legacy pre-14.00 bootstrap and the
`FPKG_FW_14_PLUS` switch were removed in v0.1.3. v0.1.7 fixes PS4 DLC/add-on
RIF handling (ShellCore signature scan and RifMgr result-mapping path, verified
on 14.23 with Cuphead + DLC), hardens boot and stability (boot sleeps removed,
mprotect walk, BearSSL stack protector, klogk gating, A53 patch after S3 wake,
rest-mode resume fixes and PPFS cleanup), and fixes kernel/FPKG/FSELF handling
(ASLR disable on 14.00–14.42, FPKG key generation and 14.20 profile sync,
GSBASE/indirect syscall/P3, TSS IST/CPU affinity and NPDRM debug-RIF ioctl
emulation). CI workflows also run on the `dev` branch. v0.1.5 fixed rest-mode wake
kernel panics with an open FPKG game (14.42 and all 14.x) and legacy PS4 FPKG
repeated-mount `0x80020060` failures; v0.1.6 adds faster alias-L2 FPKG
installation (DMA reply-header and coredump-idle polling), the 14.00/14.20
`cleanup_resume` profile sync/address-base fix, resident-patch reuse on
no-mount rest-mode wake, APPSWAP/A53MM settle waits, TSS IST placement before
IDT repointing, ClearKey unscoped unmount cleanup, a trophy launch gate on all
14.xx, rejected crypto/P3 diagnostics, `repo.json` + icon and
`tests/analyze_kstuff_log.py`. The v0.1.4 alias-L2 speedups remain: event-driven
race spin, merged A53 reads/readbacks and removal of a redundant cache-eviction
read (~51.4 s → ~20.2 s measured FPKG patch install; `DIAG RACE`, `DIAG
ALIASREAD` and `DIAG INSTALL` diagnostics go to klog and
`/data/kstuff_p3.log`). 14.23 remains the primary hardware-verified
target while 14.20/14.22/14.40/14.42 profiles are supported. ShadowMountPlus
1.7beta14a declares support for 14.00–14.42. The committed `hello_world.elf`
test payload is built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0)
and sends a `Hello, world!` system notification. Needs a real-console run.

### kstuff v0.1.7 ElKerninoStuff

ElKerninoStuff `v0.1.7` (canonical upstream `Fenix46/kstuff-ng-14.xx`, formerly
`kstuff-ng-14.23`) supports FPKG profiles for
14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42. Its PS5 14.00/14.10
alias-L2 FPKG support uses the DMA/alias-L2 bootstrap instead of the retired
WRITE_MEMORY/MP4 far-write path (A53/MSGBUF verified and the 14.10 kernel table
verified), and it includes 14.40/14.42 kernel offset tables, FPKG/MSGBUF
profiles and ShellCore tables (14.42 reuses the 14.40 A53/ShellCore layout).
The legacy pre-14.00 FPKG/A53 bootstrap, WRITE_MEMORY/far-write backends,
old worker blobs and the `FPKG_FW_14_PLUS` switch were removed in v0.1.3.
This image uses the upstream `v0.1.7` release asset directly at tag `v0.1.7`
(tag matches main HEAD `f95aaa9f18df08e31e37b465a405435b8f53e3d8`), replacing
the earlier custom fork build.

`v0.1.7` fixes PS4 DLC/add-on RIF handling (ShellCore signature scan and RifMgr
result-mapping path, verified on 14.23 with Cuphead + DLC), hardens boot and
stability (boot sleeps removed, mprotect walk, BearSSL stack protector, klogk
gating, A53 patch after S3 wake, rest-mode resume fixes and PPFS cleanup), and
fixes kernel/FPKG/FSELF handling (ASLR disable on 14.00–14.42, FPKG key
generation and 14.20 profile sync, GSBASE/indirect syscall/P3, TSS IST/CPU
affinity and NPDRM debug-RIF ioctl emulation). CI workflows also run on the
`dev` branch.

`v0.1.5` fixed rest-mode wake kernel panics with an open FPKG game on 14.42
(upstream #28) and generalized the fix to all 14.x (#29; 14.20 reuses the 14.22
delta, unverified), and fixed legacy PS4 FPKG repeated-mount failures
`0x80020060` with fresh 16-bit fake-key handle generation (#30).

`v0.1.6` speeds up alias-L2 FPKG installation by polling the DMA reply header
and coredump idle state (upstream #108 / PR #39), fixes `cleanup_resume`
profile sync/address base on 14.00 and 14.20 (#38), reuses the resident patch
on no-mount rest-mode wake, adds APPSWAP/A53MM settle waits, places TSS IST
before IDT repointing, adds ClearKey unscoped unmount cleanup and a trophy
launch gate on all 14.xx, rejects crypto/P3 diagnostics, and ships `repo.json`,
an icon and `tests/analyze_kstuff_log.py`.

`v0.1.4` remains the basis of the alias-L2 install speedups: an event-driven
race spin that stops 300 ms after the A53 coredump event is readable (8 s
fallback; race ~32 s → ~12 s), merged A53 reads/readbacks (L1[1]/touched
L2/GET_MMU snapshot in one round-trip; exec and dispatch descriptors in a
single 0x28-byte readback), and removal of a redundant cache-eviction read
(~2.9 s). Timing diagnostics `DIAG RACE`, `DIAG ALIASREAD` and `DIAG INSTALL`
are written to klog and `/data/kstuff_p3.log`; measured FPKG patch install is
~20.2 s (down from ~51.4 s) across the 14.00–14.42 profiles listed as tested
(contributor: eymenhuda PR #17). 14.23 remains the primary hardware-verified
target; 14.20, 14.22, 14.40 and 14.42 profiles are supported. Also note
kstuff-lite v1.11 only declares support for 1.00–13.60, and ShadowMountPlus's
kstuff auto-pause sysentvec table stops at 13.20, so auto-pause is unsupported
on 14.x (non-launch-blocking).


## Program from Windows

1. Extract the release ZIP from the
   [Releases page](https://github.com/alexmi256/ps5-esp32host/releases) into a
   folder.
2. Install Python 3 if needed, then run `py -m pip install "esptool>=4.8,<5"`.
3. Connect the board with a USB **data** cable. The USB/UART connector generally
   provides reliable flashing; the native USB connector also supports the S3
   ROM downloader. Identify its COM port in Windows Device Manager.
4. From the extracted folder run `py flash.py --port COM5` using the actual port.
   The script checks the image hash and the board's 16 MB flash before writing.
   Flashing replaces the existing firmware and stored web files on that board.
5. If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, and retry.
   Try `--baud 115200` if transfer errors occur. Tap RESET after programming.

On Linux use `python3` and a port such as `/dev/ttyACM0` or `/dev/ttyUSB0`.
No erase-flash command or eFuse changes are required. A failed transfer can be
retried using the ROM downloader.

## Successful flash example

![Successful ESP32-S3 N16R8 flashing on Windows](docs/flash-success.png)

This user-provided screenshot shows an ESP32-S3 with 8 MB PSRAM and detected
16 MB flash on `COM5`. The complete 16,777,216-byte image was written at
`0x00000000`, followed by **Hash of data verified** and **Flash complete**.
Your COM port and transfer time may differ. This confirms programming and
verification on the board; it does not by itself verify Wi-Fi or PS5 execution.

After the final reset, allow the board to boot and look for `PS5-Host`. If it
does not appear, tap RESET once without holding BOOT. Keep USB power connected.

## Connect the PS5

- Wi-Fi network: **PS5-Host**
- Wi-Fi password: **ps5offline**
- IP address settings: **Automatic** (built-in DHCP)
- DHCP host name: do not specify
- DNS settings: **Automatic** (DHCP advertises 192.168.4.1)
- MTU: automatic; proxy: do not use
- Board address/gateway/DNS: **192.168.4.1**, subnet mask **255.255.255.0**

The DHCP server gives clients an address in the 192.168.4.0/24 subnet and a
two-hour lease. There is no upstream Internet connection; the PS5 Internet/PSN
test may fail even when the local host works. Open **User's Guide** in Settings.
Proceed through the self-signed certificate prompt if offered by your firmware.
The board serves HTTPS on 443, HTTP on 80, and redirects guide document paths to
the homepage. On Relapse (7.00–13.60), R2 sends **kstuff → Shadow Mount Plus**.
nanoDNS is not bundled or sent: it is a passive on-console DNS proxy
(127.0.0.1/::1 UDP/53) that forwards other names upstream, while this offline
AP's DNS at 192.168.4.1 already resolves the board names and NXDOMAINs the rest
with no upstream; pointing the PS5 at 127.0.0.1 would also break the board's
User's Guide redirect. On ElNino (14.00, 14.10, 14.20, 14.22, 14.23, 14.40 or
14.42), the console redirects to `/elnino/` and the chain runs automatically.
After "Jailbreak complete", the staged overlay sender waits 15 seconds for
`elfldr` and the console to settle, then requests `kstuff.elf` (ElKerninoStuff 0.1.7)
from the board via `/send-payloads?file=kstuff.elf`. It polls `/relay-status`
until the kstuff relay reports `done` or `error` (elfldr download/spawn
complete), waits 10 seconds, then queues `shadowmountplus.elf` and polls its
status too. `hello_world.elf` stays bundled for manual diagnostic use only. The
staged build suppresses upstream ElNino's online Payload Manager auto-load so
the offline page stays on the board relay; the pldmgr ELF is not staged. The
board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. This sender is new/experimental and needs a real-console run.
The `/send-payloads` endpoint can be called manually for diagnostics, returns
HTTP 409 while another relay is running, and returns the specific failure reason
in its 400/500 response body; it falls back to the last DHCP-assigned station IP
when the requesting peer address is unavailable. `/relay-status` returns JSON
diagnostics for the current job (`file`, `state`, `connected`, elfldr HTTP
`status`, drained `bytes`, `detail`) and returns 200 with state `idle` before any
job.
Payload ELFs under `/payloads/` are served with an explicit `Content-Length`
from a PSRAM buffer because elfldr's HTTP URI loader requires `Content-Length`;
chunked responses fail silently in elfldr (the earlier relay queued the payload
but nothing ran on the console). Site assets remain chunked.

A computer on the same board Wi-Fi can check `http://192.168.4.1/status`.
`nslookup manuals.playstation.net 192.168.4.1` should return 192.168.4.1.
If the PS5 does not pick up DNS automatically, set primary DNS to 192.168.4.1.
This firmware answers ordinary UDP DNS A queries; known-name AAAA queries get
an empty answer and other names receive NXDOMAIN. It is not a general router.

The flash package embeds a local self-signed TLS key; it is not a secret shared
with an Internet service. A fresh source build generates a separate identity.
Connect only devices you trust to this Wi-Fi. Change its password in menuconfig
when building your own version.

The S3 firmware hosts files; it does not improve exploit stability or establish
payload/PS5 firmware compatibility. Physical-board and PS5 testing is still
required. USB power must remain on while serving files. The default log console
uses the native USB Serial/JTAG connection at 115200 baud.

## Source builds

Source builds need the whole repository and its ElNino submodule:

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
# or, in an existing clone:
git submodule update --init --recursive
```

The image bundles `elfldr-ps5-1360.elf`, `kexp_2026_05_25.bin`,
`hello_world.elf` (committed diagnostic payload built from `ps5-payload-sdk`
`samples/hello_world`, GPL-3.0; sends a `Hello, world!` notification; bundled
for manual diagnostics only), `shadowmountplus.elf` (standard `full` variant
only; auto-sent 10 s after kstuff's relay completes on ElNino), `kstuff.elf`
(auto-sent first on ElNino), and the ElNino site with its exact upstream
`elnino/elfldr.elf`. An optional no-ShadowMountPlus build
(`--variant noshadowmount`, or workflow input `variant=noshadowmount` with
`publish=false`) omits `payloads/shadowmountplus.elf` from the staged site,
manifest and packaged lock, patches the staged overlay
`ELNINO_AUTO_PAYLOADS` list to `['kstuff.elf']` so only kstuff is auto-sent,
and still produces the standard `ps5-host-n16r8.*` names locally. Every
published full release automatically builds and publishes this variant too as
`ps5-host-n16r8-noshadowmount.zip`, `ps5-host-n16r8-noshadowmount.bin` and
`SHA256SUMS-noshadowmount` from the same commit and payload pins. Publishing a
non-full variant to a new release is refused; `variant=noshadowmount` with
`publish=false` is only for a variant-only artifact build. The normal release
includes ShadowMountPlus plus the variant assets automatically. The bundled
`kstuff.elf` is the upstream ElKerninoStuff `v0.1.7` release from the canonical
[`Fenix46/kstuff-ng-14.xx`](https://github.com/Fenix46/kstuff-ng-14.xx)
repository tag `v0.1.7` (matching main HEAD
`f95aaa9f18df08e31e37b465a405435b8f53e3d8`). The release asset is fetched
directly with its `.sha256` sidecar (2,093,736 bytes, SHA-256
`f5d7b79fa77aea4f26bdd1396c2c3013f3316b9737ade499bba3ec4a121429da`;
upstream also publishes `repo.json` and an icon). It primarily targets 14.23
no-TF and supports FPKG profiles for 14.00, 14.10, 14.20, 14.22, 14.23, 14.40
and 14.42 (see the kstuff v0.1.7 ElKerninoStuff section above). nanoDNS is not bundled or
served in future builds (see the rationale above). `tools/prepare.py` stages
only
the runtime ElNino subset into `site/elnino/`: it strips the logo line from
`elnino/index.html`, omits `project-logo.png`, `README.md`, `LICENSE` and
`payloads/pldmgr_v0.6.6.elf`, the debug boot duplicates (`src/native/boot.js`,
`src/native/boot.original.js`) and PoC payload (`src/poc/payload.js`), stages
the repo-owned overlay `elnino-overlay/payload-sender.js` as
`elnino/src/payload-sender.js`, and patches only the staged `elnino/src/main.js`
to load and call the sender after success and return before upstream's online
pldmgr autoload block; the `elnino/` submodule files are not modified. The
staged set (including the overlay) must stay under 70 % of the SPIFFS
partition budget. The pinned ElNino commit (`c8f63be`, bumped from `8f31ebd`)
and staged file hashes go into `elnino.lock.json`, the same commit is recorded
as `elnino_commit` in `payloads.lock.json`, both locks are packaged with the
release, and the release tag includes the ElNino short commit (for example
`...-elnino-c8f63be`).

Run `bash tools/check.sh` from the repository root before building. If
[`just`](https://github.com/casey/just) is installed, `just build` (or
`just build noshadowmount`) runs the local check, payload refresh, staging,
ESP-IDF build, packaging and verification sequence; it requires ESP-IDF v5.4.2
on `PATH` or sourced via `export.sh`. `just check-updates` reports newer
upstream ElNino/ElKerninoStuff/ShadowMountPlus pins without changing the
repository, and `just update` refreshes the `elnino` submodule and payload lock
in the working tree. `just` is optional; the standalone `bash tools/check.sh`
gate does not require it. Full build and payload-pinning/publishing
instructions are in [README.md](README.md).

The scheduled (daily at 06:17 UTC) and manually dispatchable
`Check upstream updates` workflow checks ElNino, ElKerninoStuff and
ShadowMountPlus, refreshes the pins, validates with `bash tools/check.sh`,
opens/merges an update PR, and dispatches the publish workflow after an
auto-merge (or leaves the PR open for a human merge). Before auto-merging, it
waits for any PR `pull_request` checks to appear and pass (proceeding after a
short discovery window if none are reported); failed or timed-out checks leave
the PR open without merging or publishing. No PAT is needed: it uses only the
built-in `GITHUB_TOKEN`. Pushes to `main` that touch the firmware use
exactly the kstuff and ShadowMountPlus tags committed in
`payloads/payloads.lock.json` (never resolving newest), fail if the downloaded
payload metadata or computed release tag drifts from that lock, build both
variants, and publish the computed release tag if it does not already exist;
an existing tag is a notice/no-op and pull requests never publish.

When upstream ElNino marks a new PS5 firmware supported, bump the `elnino`
submodule, update the supported firmware statements here and in the two
READMEs (only advertise versions upstream marks supported, not WIP entries),
validate with `bash tools/check.sh` and
`python3 firmware/esp32s3/tools/prepare.py`, then merge to `main` so the push
builds and publishes the new release (or dispatch **Build ESP32-S3 firmware**
manually); the release includes both the full and no-ShadowMountPlus variants
automatically and existing tags no-op. The full
step-by-step procedure is under "Updating ElNino (new firmware support)" in the
root [README.md](../../README.md) and
[firmware/esp32s3/README.md](README.md). ElNino 14.x payload delivery is
automatic and experimental: the staged overlay waits 15 seconds after success
for `elfldr` and the console to settle, fetches `/send-payloads?file=kstuff.elf`
(ElKerninoStuff 0.1.7), polls `/relay-status` until that relay reports `done` or
`error`, pauses 10 seconds, then fetches
`/send-payloads?file=shadowmountplus.elf` and polls its status too.
`hello_world.elf` stays bundled for manual diagnostic use only. The staged build
suppresses upstream ElNino's online Payload Manager auto-load so the page stays
on the board relay; pldmgr is not staged. `c8f63be` adds batched beacon
telemetry, in-run `P12FD_ENTRY_MISS` fd-table reclaim retries, a rolling
`FR_SPRAY_KEEP = 8` font-range spray window to reduce WebContent memory
pressure, and an observer-client-missing restart log. Its local Node host
helper (`start.sh`, `certs/localhost.pem`, `tools/host.js`) is not staged
because the ESP32 serves the site. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. The page has no post-boot native syscall/arena code (removed after
CE-108262-9), and `/send-payloads` and `/relay-status` are also available for
manual/diagnostic use (`/send-payloads` returns 409 while a relay is busy).
ShadowMountPlus 1.7beta14a declares support for 14.00–14.42, and the committed
`hello_world.elf` test payload is built from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0). Validate on a real 14.x console.

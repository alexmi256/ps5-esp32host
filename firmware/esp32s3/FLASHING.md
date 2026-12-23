# Flash and connect

Target: ESP32-S3-WROOM-1 **N16R8** (16 MB QSPI flash, 8 MB octal PSRAM).
Do not use this image on an ESP8266, ordinary ESP32, C3, or S3 with a different
flash/PSRAM arrangement. This is a standalone offline host, not Linux.

This is the dual-chain image. It serves **Relapse** for PS5 firmware **7.00
through 13.60** and **ElNino** for **14.00, 14.10, 14.20, 14.22 and 14.23**
(from [BreadJS/elnino](https://github.com/BreadJS/elnino) by BreadJS, Ascend
and GK1899, pinned as a git submodule). The homepage routes any **14.x** console
automatically to `/elnino/`. Other 14.x versions land on ElNino's unsupported
page. On ElNino, 14.x payload delivery is automatic (new/experimental): after
the chain succeeds, a repo-owned overlay sender runs a temporary diagnostic
sequence: it waits 15 seconds for `elfldr` and the console to settle, then
fetches same-origin `/send-payloads?file=hello_world.elf` from the board, polls
`/relay-status` until that relay reports `done` or `error` (elfldr
download/spawn complete), pauses 10 seconds, and only then fetches
`/send-payloads?file=kstuff.elf` (ElKerninoStuff 0.1.1-candidate-14.20),
polling its relay status too. `hello_world.elf` tests relay-completion timing and the 10-second
pause. `shadowmountplus.elf` remains bundled and allowlisted but is not
auto-sent in this test build (manual `/send-payloads?file=...` still works). The board relays
each request by sending elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021; post-boot native syscall/arena calls were removed from the page after
CE-108262-9. `/send-payloads?file=<name>` is also available for
manual/diagnostic use: it accepts percent-encoded names and extra query
parameters, enforces the exact payload allowlist, returns HTTP 409 while
another relay is running, falls back from the requesting peer to the last
DHCP-assigned station IP, and returns the failure reason in 400/500 response
bodies. `/relay-status` returns JSON diagnostics for the current job (`file`,
`state`, `connected`, elfldr HTTP `status`, drained `bytes`, `detail`) and
returns 200 with state `idle` before any job. The bundled `kstuff.elf` is the experimental
ElKerninoStuff `0.1.1-candidate-14.20` test build (`alexmi256/kstuff-ng-14.23`
release `candidate-14.20-5e2054f`), based on upstream `Fenix46/kstuff-ng-14.23`
`v0.1.1` (commit `1df18a5`, candidate commit `5e2054f`). It clones the 14.23
FPKG profile rows for 14.20; this is experimental and may work or may panic.
Stock v0.1.1 had no 14.20 or 14.22 FPKG profile; 14.22 still has no profile and
remains unsupported (see the 14.20 FPKG profile candidate section below). ShadowMountPlus
1.7beta14a declares support for 14.00–14.42. The committed `hello_world.elf`
test payload is built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0)
and sends a `Hello, world!` system notification. Needs a real-console run.

### 14.20 FPKG profile candidate (experimental)

Stock ElKerninoStuff `v0.1.1` (`Fenix46/kstuff-ng-14.23`) includes
core/shellcore 14.20 offsets, but its FPKG profile table has entries only for
14.00, 14.10 and 14.23 (there is no 14.20 or 14.22 FPKG profile). On 14.20,
`fpkg_patch_firmware_supported(0x14200000)` finds no profile: kstuff logs
`FPKG patch does not support system firmware 0x14200000`, notifies "FPKG patch
installation failed. FPKG is disabled.", and leaves FPKG patching off. FPKG
installation can still appear to work, but launching installed FPKGs fails
because the fake-package verification/mount patches are disabled.

This test build bundles the experimental fork release
`alexmi256/kstuff-ng-14.23` `candidate-14.20-5e2054f` (base ElKerninoStuff
`0.1.1` / upstream commit `1df18a5d40820d8e71a052a3dfe38cf93487d39a`, candidate
commit `5e2054f3c6db001efdeaf34cb5965c0b4735054c`; welcome notification
`ElKerninoStuff 0.1.1-candidate-14.20`). It clones the 14.23 FPKG profile rows
for 14.20 in `src/fpkg/fpkg_profiles.inc`,
`src/fpkg/fpkg_msgbuf_profiles.inc`, `include/fpkg-firmware-profile.h` and the
`fpkg_target_profiles` table to test FPKG launching on 14.20. This is
experimental: the cloned profile may work or it may panic; validate on a real
14.20 console. 14.22 is still unsupported because it has no FPKG profile rows.
ShadowMountPlus itself runs, and its mount/install/scanner logic is
firmware-agnostic; this is a kstuff FPKG profile issue, not a ShadowMountPlus
14.23 issue. A proper 14.20 profile still needs upstream support from
Fenix46/BreadJS or testing on a 14.23 console; do not guess or synthesize a
profile beyond this candidate test. Also note kstuff-lite v1.11 only declares
support for 1.00–13.60, and ShadowMountPlus's kstuff auto-pause sysentvec table
stops at 13.20, so auto-pause is unsupported on 14.x (non-launch-blocking).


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
User's Guide redirect. On ElNino (14.00, 14.10, 14.20, 14.22 or 14.23), the
console redirects to `/elnino/` and the chain runs automatically. After
"Jailbreak complete", the staged overlay sender waits 15 seconds for `elfldr`
and the console to settle, then runs the temporary diagnostic sequence:
automatically request `hello_world.elf` then `kstuff.elf` (ElKerninoStuff
0.1.1-candidate-14.20) from the board via `/send-payloads?file=<name>`. It polls
`/relay-status` until the `hello_world.elf` relay reports `done` or `error`
(elfldr download/spawn complete), waits 10 seconds, then queues `kstuff.elf`
and polls its status too. `shadowmountplus.elf` stays bundled and allowlisted
but is not auto-sent in this test build; send it manually with
`/send-payloads?file=shadowmountplus.elf` if needed. `hello_world.elf` tests
relay-completion timing and the 10-second pause. The board sends elfldr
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
`samples/hello_world`, GPL-3.0; sends a `Hello, world!` notification; auto-sent
first in the temporary ElNino sequence to test relay timing and the 10 s pause),
`shadowmountplus.elf` (bundled/allowlisted, not auto-sent in this test build),
`kstuff.elf`,
and the ElNino site with its exact upstream `elnino/elfldr.elf`. The bundled
`kstuff.elf` is the experimental ElKerninoStuff `0.1.1-candidate-14.20` test
build from
[`alexmi256/kstuff-ng-14.23`](https://github.com/alexmi256/kstuff-ng-14.23/releases/tag/candidate-14.20-5e2054f)
(2,071,064 bytes, SHA-256
`936ad0b6ea9b23a486940db512993153670e6d5aec19a6c193bd02c4a6be40e8`, resolved
directly from the fork release asset with its `.sha256` sidecar). It is based
on upstream ElKerninoStuff `v0.1.1` (`Fenix46/kstuff-ng-14.23` commit
`1df18a5`) at candidate commit `5e2054f`, clones the 14.23 FPKG profile rows for
14.20 (welcome notification `ElKerninoStuff 0.1.1-candidate-14.20`), and is
experimental: it may work or it may panic. 14.22 still has no FPKG profile and
remains unsupported (see the 14.20 FPKG profile candidate section above). nanoDNS is not bundled or
served in future builds (see the rationale above). `tools/prepare.py` stages
only
the runtime ElNino subset into `site/elnino/`: it strips the logo line from
`elnino/index.html`, omits `project-logo.png`, `README.md`, the debug boot
duplicates (`src/native/boot.js`, `src/native/boot.original.js`) and PoC payload
(`src/poc/payload.js`), stages the repo-owned overlay
`elnino-overlay/payload-sender.js` as `elnino/src/payload-sender.js`, and
patches only the staged `elnino/src/main.js` to load and call the sender after
success; the `elnino/` submodule files are not modified. The staged set
(including the overlay) must stay under 70 % of the SPIFFS partition budget. The pinned ElNino commit and staged file hashes go into
`elnino.lock.json`, the same commit is recorded as `elnino_commit` in
`payloads.lock.json`, both locks are packaged with the release, and the release
tag includes the ElNino short commit (for example `...-elnino-34bfec1`).

Run `bash tools/check.sh` from the repository root before building. Full build
and payload-pinning/publishing instructions are in [README.md](README.md).

When upstream ElNino marks a new PS5 firmware supported, bump the `elnino`
submodule, update the supported firmware statements here and in the two
READMEs (only advertise versions upstream marks supported, not WIP entries),
validate with `bash tools/check.sh` and
`python3 firmware/esp32s3/tools/prepare.py`, then publish
via the **Build ESP32-S3 firmware** workflow and flash the new release. The full
step-by-step procedure is under "Updating ElNino (new firmware support)" in the
root [README.md](../../README.md) and
[firmware/esp32s3/README.md](README.md). ElNino 14.x payload delivery is
automatic and experimental: the staged overlay sender runs the temporary
diagnostic sequence, waiting 15 seconds after success for `elfldr` and the
console to settle, fetching `/send-payloads?file=hello_world.elf`, polling
`/relay-status` until that relay reports `done` or `error`, pausing 10 seconds,
then fetching `/send-payloads?file=kstuff.elf` (ElKerninoStuff
0.1.1-candidate-14.20) and polling its status too. `shadowmountplus.elf` stays bundled and allowlisted but
is not auto-sent in this test build (manual only); `hello_world.elf` tests
relay-completion timing and the 10-second pause. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. The page has no post-boot native syscall/arena code (removed after
CE-108262-9), and `/send-payloads` and `/relay-status` are also available for
manual/diagnostic use (`/send-payloads` returns 409 while a relay is busy).
ShadowMountPlus 1.7beta14a declares support for 14.00–14.42, and the committed
`hello_world.elf` test payload is built from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0). Validate on a real 14.x console.

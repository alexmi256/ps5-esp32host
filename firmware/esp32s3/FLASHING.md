# Flash and connect

Target: ESP32-S3-WROOM-1 **N16R8** (16 MB QSPI flash, 8 MB octal PSRAM).
Do not use this image on an ESP8266, ordinary ESP32, C3, or S3 with a different
flash/PSRAM arrangement. This is a standalone offline host, not Linux.

This is the dual-chain image. It serves **Relapse** for PS5 firmware **7.00
through 13.60** and **ElNino** for **14.00, 14.10, 14.20, 14.22 and 14.23**
(from [BreadJS/elnino](https://github.com/BreadJS/elnino) by BreadJS, Ascend
and GK1899, pinned as a git submodule). The homepage routes any **14.x** console
automatically to `/elnino/`. Other 14.x versions land on ElNino's unsupported
page. On ElNino, 14.x payload delivery is automatic (new/experimental
diagnostic 14.20 build): after the chain succeeds, a repo-owned overlay sender
waits 15 seconds for `elfldr` and the console to settle, then requests
`/send-payloads?file=kstuff.elf`, pauses 10 seconds, requests
`/send-payloads?file=shadowmountplus.elf`, pauses 10 seconds, and requests
`/send-payloads?file=nanodns.elf`. The board relays each request by sending
elfldr `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP
on port 9021; post-boot native syscall/arena calls were removed from the page
after CE-108262-9. `/send-payloads?file=<name>` is also available for
manual/diagnostic use: it accepts percent-encoded names and extra query
parameters, enforces the exact payload allowlist, falls back from the requesting
peer to the last DHCP-assigned station IP, and returns the failure reason in
400/500 response bodies. All three bundled payloads are now auto-sent.
`hello_world.elf` remains bundled for diagnostics only and is not auto-sent. The
pinned Fenix46/kstuff-ng-14.23 fork's FPKG profile table covers 14.00, 14.10 and
14.23 only (no 14.20 profile), so kstuff remains experimental on 14.20 and
ShadowMountPlus may wait if kstuff does not start. ShadowMountPlus 1.7beta14
declares support for 14.00–14.42. `nanodns.elf` is included in this test build
for observation, but nanoDNS 0.4 (PS5 1.00–14.23 support per its release notes)
is a passive on-console DNS proxy that binds loopback UDP/53 by default and is
effectively inert on this offline host: DHCP DNS is `192.168.4.1`, the board
returns NXDOMAIN for names other than `manuals.playstation.net` and
`ps5.host`, and there is no upstream Internet. Even pointing console DNS at
`127.0.0.1` would override `manuals.playstation.net` to `0.0.0.0` and break the
board's User's Guide redirect, so dropping it from auto-send later is
recommended. The committed `hello_world.elf` test payload is built from
`ps5-payload-sdk` `samples/hello_world` (GPL-3.0) and sends a `Hello, world!`
system notification. Needs a real-console run.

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
the homepage. On Relapse (7.00–13.60), R2 sends **nanoDNS → Shadow Mount Plus →
kstuff**. On ElNino (14.00, 14.10, 14.20, 14.22 or 14.23), the console
redirects to `/elnino/` and the chain runs automatically. After "Jailbreak
complete", the staged overlay sender waits 15 seconds for `elfldr` and the
console to settle, then automatically requests **kstuff → ShadowMountPlus →
nanoDNS** from the board via `/send-payloads?file=<name>` with a 10-second pause
between payloads; the board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. All three payloads are now included; `hello_world.elf` remains bundled for
diagnostics only and is not auto-sent. kstuff is experimental on 14.20 (the
pinned fork has no 14.20 FPKG profile), so ShadowMountPlus may wait if kstuff
does not start. nanoDNS 0.4 declares PS5 1.00–14.23 support, but is a passive
loopback DNS proxy that does no useful work on this offline host (see the note
above); consider dropping it from auto-send later. This sender is a diagnostic
build for 14.20, is new/experimental and needs a real-console run.
The `/send-payloads` endpoint can be called manually for diagnostics and returns
the specific failure reason in its 400/500 response body; it falls back to the
last DHCP-assigned station IP when the requesting peer address is unavailable.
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
`hello_world.elf` (committed diagnostic test payload built from `ps5-payload-sdk`
`samples/hello_world`, GPL-3.0; sends a `Hello, world!` notification, not
auto-sent), `nanodns.elf`, `shadowmountplus.elf`, `kstuff.elf`, and the ElNino
site with its exact upstream `elnino/elfldr.elf`. The bundled `kstuff.elf` is the
custom experimental Fenix46/kstuff-ng-14.23 no-TF 14.xx build
(`feat/14.23-no-tf`, commit `0c9b1496`, not an EchoStretch release), pinned via
the `alexmi256/kstuff-ng-14.23` fork release `14.23-no-tf-0c9b149`;
EchoStretch/kstuff-ng remains upstream credit. Its FPKG profile table covers
14.00, 14.10 and 14.23 only, with no 14.20 profile, so it remains experimental
on 14.20 and ShadowMountPlus may wait if kstuff does not start. `tools/prepare.py` stages only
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
automatic and experimental (diagnostic 14.20 build): the staged overlay sender
waits 15 seconds after success for `elfldr` and the console to settle, requests
`/send-payloads?file=kstuff.elf` from the board, pauses 10 seconds, requests
`/send-payloads?file=shadowmountplus.elf`, pauses 10 seconds, and requests
`/send-payloads?file=nanodns.elf`; the board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. The page has no post-boot native syscall/arena code (removed after
CE-108262-9), and `/send-payloads` is also available for manual/diagnostic use.
`hello_world.elf` remains bundled only for diagnostics and is not auto-sent.
kstuff is included in the automatic sequence but remains experimental on 14.20
because the pinned Fenix46/kstuff-ng-14.23 fork has no 14.20 FPKG profile (only
14.00, 14.10 and 14.23), so ShadowMountPlus may wait if kstuff does not start.
ShadowMountPlus 1.7beta14 declares support for 14.00–14.42. `nanodns.elf` is
kept in this test build for observation, but nanoDNS 0.4 is a passive loopback
DNS proxy that is effectively inert on this offline host (board DNS at
192.168.4.1 NXDOMAINs other names, no upstream Internet; its default overrides
would also map `manuals.playstation.net` to `0.0.0.0`); its 0.4 release notes
state PS5 1.00–14.23 / PS4 1.00–14.02 support, not 13.60, and it should be
dropped from auto-send later. The committed `hello_world.elf` test payload is
built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0). Validate on a
real 14.x console.

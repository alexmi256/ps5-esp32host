# Payload delivery

Device-side behavior for sending bundled PS5 payloads from the ESP32-S3 host.
Current payload versions and upstream links are in the root
[README](../README.md#bundled-versions); build, staging and lock details are in
[DEVELOPMENT.md](DEVELOPMENT.md).

## Bundled files and roles

- `kstuff.elf`: kernel/FPKG payload sent first on both chains.
- `shadowmountplus.elf`: sent after kstuff on the full build.
- `hello_world.elf`: committed diagnostic payload (built from
  `ps5-payload-sdk` `samples/hello_world`, GPL-3.0). It sends a
  `Hello, world!` system notification and stays bundled for manual diagnostics
  only; it is never auto-sent.
- `elfldr.elf` (Re)Lapse/ElNino loader and `elfldr-ps5-1360.elf` are served as
  part of the exploit sites.
- `pldmgr` and `nanoDNS` are not bundled or sent (see below).

## Relapse (PS5 7.00–13.60)

After the exploit starts the ELF loader, press **R2** on the console. The
Relapse site sends, in order:

1. `kstuff.elf`
2. `shadowmountplus.elf` (full variant only)

The no-ShadowMountPlus variant omits the second payload.

## ElNino (PS5 14.x, automatic)

Automatic delivery comes from a repo-owned overlay,
`firmware/esp32s3/elnino-overlay/payload-sender.js`. `prepare.py` stages it as
`elnino/src/payload-sender.js` and patches the staged `elnino/src/main.js` to
load it and call the sender after jailbreak success. The `elnino/` submodule
itself is never modified.

After **Jailbreak complete**, the staged sender runs automatically:

1. Wait **15 seconds** for `elfldr` and the console to settle.
2. Request `/send-payloads?file=kstuff.elf`.
3. Poll `GET /relay-status?file=kstuff.elf` until the relay reports `done` or
   `error` (elfldr download/spawn complete).
4. Wait **10 seconds**.
5. Request `/send-payloads?file=shadowmountplus.elf` and poll its relay status.
   In the no-ShadowMountPlus variant the configured list is
   `['kstuff.elf']`, so only kstuff is sent; the 10-second pause is only
   inserted between multiple configured payloads.

The sender is new/experimental and should be validated on a real 14.x console.

The overlay performs **no post-boot native syscall or arena calls**; that path
was removed after it caused CE-108262-9.

## Board relay endpoints

### `GET /send-payloads?file=<name>`

Also available for manual/diagnostic calls:

- Query values are percent-decoded; extra parameters are ignored.
- Only exact allowlisted bundled filenames are accepted.
- The target is the requesting IPv4 peer, or the last DHCP-assigned station IP
  when the requesting peer address is unavailable.
- Returns HTTP 409 while another relay is running.
- Error responses include the failure reason in the body; the overlay logs it
  on non-OK responses.

For each accepted request the board sends elfldr's HTTP loader request to the
console's DHCP IP on port 9021:

```text
GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0
```

`pipe=0` keeps the spawned payload from inheriting elfldr's client connection.

### `GET /relay-status`

Returns JSON diagnostics with `file`, `state`, `connected`, elfldr HTTP
`status`, drained `bytes` and `detail`. `state` is one of
`idle`/`running`/`done`/`error`. It returns HTTP 200 with state `idle` before
the first job. Pass `?file=<name>` to select the job.

### Payload serving and `Content-Length`

Payload ELFs under `/payloads/` are served with an explicit `Content-Length`
from a PSRAM buffer (single `httpd_resp_send`). elfldr's HTTP URI client
requires `Content-Length`; chunked responses fail silently in elfldr, which is
why the relay could previously queue a payload without anything running.
Browser site assets remain streamed in 8 KiB chunks.

## Offline adaptation and pldmgr suppression

The staged ElNino build suppresses upstream's online Payload Manager auto-load.
That upstream code performs a top-level navigation to `raw.githubusercontent.com`,
which is unreachable on this offline AP and would navigate away from the board
relay page. The `pldmgr` ELF is not bundled.

`prepare.py` patching of the staged `src/main.js` fails loudly if the upstream
anchors (including the pldmgr autoload URL line) disappear.

## hello_world and nanoDNS decisions

`hello_world.elf` is committed directly rather than pinned in
`payloads.lock.json`. It stays bundled for manual diagnostics only and is not
auto-sent by ElNino or Relapse R2.

nanoDNS is **not bundled or served** by this build. Upstream
`drakmor/nanoDNS` is a passive on-console DNS proxy that binds UDP/53
(`127.0.0.1`/`::1`), overrides Sony domains to `0.0.0.0`, and forwards other
names to Internet resolvers. This offline ESP32 AP already answers DNS at
`192.168.4.1`: `manuals.playstation.net` and `ps5.host` resolve to the board,
and everything else is NXDOMAIN. Pointing the PS5 at `127.0.0.1` would also
break the board's User's Guide redirect, so nanoDNS is dropped from all builds
and is not sent by ElNino or Relapse R2.

## PS5 and PC network notes

- The board runs a WPA2 2.4 GHz access point (`PS5-Host` / `ps5offline`), up to
  four clients. Built-in DHCP serves `192.168.4.0/24` (gateway and DNS
  `192.168.4.1`, mask `255.255.255.0`, two-hour lease) and logs each assigned
  IP over serial.
- There is no upstream Internet connection. An Internet/PSN test can fail even
  while local hosting works.
- DNS answers ordinary UDP A queries; known-name AAAA queries get an empty
  answer, and unknown names receive NXDOMAIN. It is not a general router.
- HTTP (80) and HTTPS (443) serve the same read-only SPIFFS site. The homepage
  sends 14.x consoles to `/elnino/` and redirects guide document paths to `/`.
  HTTPS uses a locally generated self-signed identity; connect only devices
  you trust to this Wi-Fi and change the password in menuconfig for custom
  builds.
- From a computer on `PS5-Host`, check `http://192.168.4.1/status`,
  `nslookup manuals.playstation.net 192.168.4.1`, or
  `curl -k https://192.168.4.1/`. The default serial console is native USB
  Serial/JTAG at 115200 baud.
- The board hosts files only; it does not improve exploit stability or
  establish payload/firmware compatibility. Keep USB power connected while
  serving files.

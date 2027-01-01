# Flash and connect

Target: ESP32-S3-WROOM-1 **N16R8** (16 MB QSPI flash, 8 MB octal PSRAM). Do not
use this image on an ESP8266, ordinary ESP32, C3, or S3 with a different
flash/PSRAM arrangement. This is a standalone offline host, not Linux.

This is the dual-chain image. It serves **Relapse** for PS5 firmware **7.00
through 13.60** and **ElNino** for **14.00, 14.10, 14.20, 14.22, 14.23, 14.40
and 14.42** (from [BreadJS/elnino](https://github.com/BreadJS/elnino) by
BreadJS, Ascend and GK1899). The homepage routes any **14.x** console
automatically to `/elnino/`; other 14.x versions land on ElNino's unsupported
page. On Relapse, press **R2** after the exploit starts the ELF loader to send
kstuff then ShadowMountPlus. On ElNino, payload delivery is automatic after
jailbreak success (new/experimental): the staged overlay waits 15 seconds,
sends kstuff, waits for its relay to finish, waits 10 seconds, then sends
ShadowMountPlus. `hello_world.elf` stays bundled for manual diagnostics only;
manual `/send-payloads?file=...` still works. nanoDNS is not bundled or sent.
See [docs/PAYLOAD-DELIVERY.md](../../docs/PAYLOAD-DELIVERY.md) for exact timing,
relay endpoints and network details.

## Program from Windows

1. Extract the release ZIP from the
   [Releases page](https://github.com/alexmi256/ps5-esp32host/releases) into a
   folder. The full release includes ShadowMountPlus; the
   `ps5-host-n16r8-noshadowmount` assets omit it and make ElNino auto-send only
   kstuff.
2. Install Python 3 if needed, then run
   `py -m pip install "esptool>=4.8,<5"`.
3. Connect the board with a USB **data** cable. The USB/UART connector generally
   provides reliable flashing; the native USB connector also supports the S3
   ROM downloader. Identify its COM port in Windows Device Manager.
4. From the extracted folder run `py flash.py --port COM5` using the actual
   port. The script checks the image hash and the board's 16 MB flash before
   writing. Flashing replaces the existing firmware and stored web files on
   that board.
5. If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, and
   retry. Try `--baud 115200` if transfer errors occur. Tap RESET after
   programming.

On Linux use `python3` and a port such as `/dev/ttyACM0` or `/dev/ttyUSB0`. No
erase-flash command or eFuse changes are required. A failed transfer can be
retried using the ROM downloader. The `.bin` image can also be written with
`esptool`/ESP-IDF at offset `0x0`.

## Successful flash example

![Successful ESP32-S3 N16R8 flashing on Windows](docs/flash-success.png)

This screenshot shows an ESP32-S3 with 8 MB PSRAM and detected 16 MB flash on
`COM5`: the complete 16,777,216-byte image was written at `0x00000000`,
followed by **Hash of data verified** and **Flash complete**. Your COM port and
transfer time may differ. This confirms programming and verification on the
board; it does not by itself verify Wi-Fi or PS5 execution.

After the final reset, allow the board to boot and look for `PS5-Host`. If it
does not appear, tap RESET once without holding BOOT. Keep USB power connected.

## Connect the PS5

| Setting | Value |
| --- | --- |
| Wi-Fi network | **PS5-Host** |
| Wi-Fi password | **ps5offline** |
| IP address | **Automatic** (built-in DHCP) |
| DHCP host name | Do not specify |
| DNS | **Automatic** (DHCP advertises 192.168.4.1) |
| MTU | Automatic |
| Proxy | Do not use |
| Board address / gateway / DNS | **192.168.4.1** |
| Subnet mask | **255.255.255.0** |

The DHCP server gives clients an address in the `192.168.4.0/24` subnet with a
two-hour lease. There is no upstream Internet connection; the PS5
Internet/PSN test may fail even when the local host works. Open **User's
Guide** in Settings and proceed through the self-signed certificate prompt if
offered by your firmware. The board serves HTTPS on 443, HTTP on 80, and
redirects guide document paths to the homepage. If the PS5 does not pick up DNS
automatically, set primary DNS to `192.168.4.1`.

The flash package embeds a local self-signed TLS key; it is not a secret shared
with an Internet service. A fresh source build generates a separate identity.
Connect only devices you trust to this Wi-Fi. Change its password in menuconfig
when building your own version.

## Troubleshooting

A computer on the same board Wi-Fi can check `http://192.168.4.1/status`.
`nslookup manuals.playstation.net 192.168.4.1` should return `192.168.4.1`.
The firmware answers ordinary UDP DNS A queries; known-name AAAA queries get an
empty answer and other names receive NXDOMAIN. It is not a general router.

- No `PS5-Host` network: tap RESET once without holding BOOT, check USB power
  and that you flashed the N16R8 image.
- Flash connection failure: use a USB data cable, try the UART connector, hold
  BOOT while tapping RESET, or lower the baud rate.
- Certificate warning: continue past the local certificate prompt.
- Exploit stalls or crashes: reload the page or reboot the console. Firmware
  ranges describe exploit support, not guaranteed payload compatibility.
- Auto-send appears stuck: allow the 15-second settle and 10-second pause; the
  overlay reports relay errors.

Logs use the native USB Serial/JTAG connection at 115200 baud. The S3 firmware
hosts files; it does not improve exploit stability or establish payload/PS5
firmware compatibility. Physical-board and PS5 testing is still required. USB
power must remain on while serving files.

For source builds, staging, payload updating, release automation and custom
builds see [docs/DEVELOPMENT.md](../../docs/DEVELOPMENT.md) and the
[firmware README](README.md).

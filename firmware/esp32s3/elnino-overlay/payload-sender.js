//#region Automatic payload sender
// Repo-owned ElNino overlay: after ElNino succeeds, elfldr is listening on
// 127.0.0.1:9021 and accepts one ELF per connection. These helpers stream the
// bundled payloads from the board to elfldr in small arena chunks so a whole
// multi-megabyte ELF is never copied into the ~64 KiB stage arena.

const ELNINO_ELF_PORT = 9021;
const ELNINO_CONNECT_ATTEMPTS = 120;
const ELNINO_CONNECT_DELAY_MS = 250;
const ELNINO_INITIAL_DELAY_MS = 10000;
const ELNINO_PAYLOAD_CHUNK_SIZE = 16 * 1024;
const ELNINO_PAYLOAD_PAUSE_MS = 10000;

function elnino_error_text(error) {
  return error && error.message ? error.message : String(error);
}

function elnino_sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Opens a connected loopback socket to elfldr. Returns the fd, or null when
// elfldr is not listening yet. The fd is a kernel handle, so it stays valid
// after the arena allocation used to build sockaddr is released.
function elnino_open_elfldr_socket() {
  const mark = arena_mark();
  let fd = null;
  try {
    fd = native_syscall(SYSCALL.socket, [AF_INET, SOCK_STREAM, 0]);
    if (fd < 0n) return null;

    const enable = malloc(4);
    write32(enable, 1);
    native_syscall(SYSCALL.setsockopt, [fd, SOL_SOCKET, SO_NOSIGPIPE, enable, 4]);

    const sockaddr = malloc(16);
    write64(sockaddr, 0);
    write64(sockaddr + 8, 0);
    write8(sockaddr, 16); // sin_len
    write8(sockaddr + 1, AF_INET); // sin_family
    write16(sockaddr + 2, ((ELNINO_ELF_PORT & 0xff) << 8) | ((ELNINO_ELF_PORT >> 8) & 0xff)); // sin_port
    write32(sockaddr + 4, 0x0100007f); // 127.0.0.1 in network byte order

    const result = native_syscall(SYSCALL.connect, [fd, sockaddr, 16]);
    if (result !== 0n) return null;

    const connected = fd;
    fd = null;
    return connected;
  } finally {
    if (fd !== null) {
      try {
        native_syscall(SYSCALL.close, [fd]);
      } catch (ignore) {}
    }
    arena_release(mark);
  }
}

// Retries connecting to elfldr and returns the connected fd for the whole
// payload stream. Each retry opens a fresh socket; failed attempts are closed
// immediately, and no empty readiness probe connection is made.
async function elnino_connect_elfldr(name) {
  logger.info(`Waiting for elfldr on 127.0.0.1:${ELNINO_ELF_PORT} for ${name}...`);

  let lastError = null;
  for (let attempt = 1; attempt <= ELNINO_CONNECT_ATTEMPTS; attempt++) {
    try {
      const fd = elnino_open_elfldr_socket();
      if (fd !== null) {
        logger.info(
          `Connected to elfldr on 127.0.0.1:${ELNINO_ELF_PORT} for ${name} (attempt ${attempt}).`
        );
        return fd;
      }
    } catch (error) {
      lastError = error;
    }

    if (attempt % 20 === 0) {
      logger.info(`Still waiting for elfldr (${attempt}/${ELNINO_CONNECT_ATTEMPTS})...`);
    }
    if (attempt < ELNINO_CONNECT_ATTEMPTS) {
      await elnino_sleep(ELNINO_CONNECT_DELAY_MS);
    }
  }

  const detail = lastError ? `: ${elnino_error_text(lastError)}` : '';
  throw new Error(
    `Timed out waiting for elfldr on 127.0.0.1:${ELNINO_ELF_PORT} for ${name} after ` +
    `${ELNINO_CONNECT_ATTEMPTS} attempts${detail}.`
  );
}

async function elnino_fetch_payload(name) {
  // Absolute path: the ElNino page is served from /elnino/, while the bundled
  // payloads live at /payloads/<name> on the board.
  const url = `/payloads/${name}`;
  logger.info(`Fetching ${url}...`);

  const response = await fetch(url);
  if (!response || !response.ok) {
    const status = response ? response.status : 'no response';
    throw new Error(`Failed to fetch ${url}: HTTP ${status}`);
  }

  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes.length < 4 ||
      bytes[0] !== 0x7f || bytes[1] !== 0x45 ||
      bytes[2] !== 0x4c || bytes[3] !== 0x46) {
    throw new Error(`${url} is not an ELF file (bad magic)`);
  }
  return bytes;
}

async function elnino_send_payload(name) {
  const bytes = await elnino_fetch_payload(name);

  logger.info(`Sending ${name} (${bytes.length} bytes) to elfldr...`);
  const fd = await elnino_connect_elfldr(name);

  let sentTotal = 0;
  try {
    for (let offset = 0; offset < bytes.length; offset += ELNINO_PAYLOAD_CHUNK_SIZE) {
      const length = Math.min(ELNINO_PAYLOAD_CHUNK_SIZE, bytes.length - offset);
      const mark = arena_mark();
      try {
        const buffer = malloc(length);
        write_buffer(buffer, bytes.subarray(offset, offset + length));

        let chunkSent = 0;
        while (chunkSent < length) {
          const written = native_syscall(SYSCALL.write, [
            fd,
            buffer + chunkSent,
            length - chunkSent,
          ]);
          if (written <= 0n) {
            throw new Error(`write failed for ${name}: ${to_hex(written)}`);
          }
          chunkSent += Number(written);
        }
        sentTotal += chunkSent;
      } finally {
        arena_release(mark);
      }
    }
    logger.info(`Sent ${name}: ${sentTotal} bytes.`);
    return sentTotal;
  } finally {
    native_syscall(SYSCALL.close, [fd]);
  }
}

async function elnino_send_payloads() {
  logger.info('Automatic payload sender starting.');
  try {
    // Let elfldr and the console settle after jailbreak success before making
    // any loopback connection or starting a payload transfer.
    logger.info(
      `Waiting ${ELNINO_INITIAL_DELAY_MS / 1000} seconds after jailbreak success before contacting elfldr...`
    );
    await elnino_sleep(ELNINO_INITIAL_DELAY_MS);

    // kstuff is skipped for now: the pinned Fenix46/kstuff-ng-14.23 fork's
    // FPKG profile table covers 14.00, 14.10 and 14.23 only (no 14.20
    // profile), and loading it on 14.20 triggered CE-108262-9 / low-memory
    // system errors. Re-enable it once a build with a 14.20 profile is tested.

    // nanoDNS is skipped for now: nanoDNS 0.4 only declares support through
    // 13.60. Re-enable it when upstream supports the 14.x range this chain
    // targets.

    // Diagnostic 14.20 sequence: hello-world test payload then ShadowMountPlus
    // (which declares support for 14.00-14.42), with a 10-second pause.
    try {
      await elnino_send_payload('hello_world.elf');
    } catch (error) {
      logger.error(`Failed to send hello_world.elf: ${elnino_error_text(error)}`);
    }

    logger.info(`Pausing ${ELNINO_PAYLOAD_PAUSE_MS / 1000} seconds before the next payload...`);
    await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);

    try {
      await elnino_send_payload('shadowmountplus.elf');
    } catch (error) {
      logger.error(`Failed to send shadowmountplus.elf: ${elnino_error_text(error)}`);
    }

    logger.info('Automatic payload sender finished.');
  } catch (error) {
    logger.error(`Automatic payload sender failed: ${elnino_error_text(error)}`);
  }
}
//#endregion

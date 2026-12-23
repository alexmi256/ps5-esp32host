//#region Automatic payload sender
// Repo-owned ElNino overlay: after ElNino succeeds, ask the board to relay the
// bundled payloads through elfldr's HTTP ?uri= loader. The page only makes
// same-origin HTTP requests to the board; no post-boot native calls are made.

const ELNINO_INITIAL_DELAY_MS = 15000;
const ELNINO_PAYLOAD_PAUSE_MS = 10000;

function elnino_error_text(error) {
  return error && error.message ? error.message : String(error);
}

function elnino_sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function elnino_request_payload(name) {
  logger.info(`Asking board to relay ${name}...`);
  const response = await fetch('/send-payloads?file=' + encodeURIComponent(name), {cache: 'no-store'});
  if (!response) {
    throw new Error(`Failed to queue ${name}: no response`);
  }
  if (!response.ok) {
    let body = '';
    try {
      body = (await response.text()).trim().slice(0, 512);
    } catch (error) {
      body = '';
    }
    throw new Error(
      `Failed to queue ${name}: HTTP ${response.status}${body ? ': ' + body : ''}`
    );
  }
  logger.info(`Board queued ${name} for elfldr.`);
}

async function elnino_send_payloads() {
  logger.info('Automatic payload sender starting.');
  try {
    // Let elfldr and the console settle after jailbreak success before the
    // board contacts the console.
    logger.info(
      `Waiting ${ELNINO_INITIAL_DELAY_MS / 1000} seconds after jailbreak success before contacting the board...`
    );
    await elnino_sleep(ELNINO_INITIAL_DELAY_MS);

    // Auto-send all three bundled payloads in order:
    // kstuff.elf -> shadowmountplus.elf -> nanodns.elf, pausing 10 seconds
    // between payloads (never after the last one). Each request is isolated so
    // one failure does not stop later payloads.
    //
    // kstuff is the pinned experimental Fenix46/kstuff-ng-14.23 fork; its FPKG
    // profile table covers 14.00, 14.10 and 14.23 only (no 14.20 profile), so
    // ShadowMountPlus may wait if kstuff does not start on 14.20.
    //
    // nanoDNS is included per request for observation, but it is a passive
    // on-console DNS proxy (binds 127.0.0.1/::1 UDP 53 by default). On this
    // offline ESP32 host DHCP advertises 192.168.4.1 as DNS and the board only
    // answers manuals.playstation.net and ps5.host (NXDOMAIN otherwise), with
    // no upstream internet, so nanoDNS receives no system queries and is
    // effectively inert here. It can be dropped from the ESP32 auto-send later.
    //
    // hello_world.elf stays bundled for diagnostics only and is not auto-sent.

    try {
      await elnino_request_payload('kstuff.elf');
    } catch (error) {
      logger.error(elnino_error_text(error));
    }

    logger.info(`Pausing ${ELNINO_PAYLOAD_PAUSE_MS / 1000} seconds before the next payload...`);
    await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);

    try {
      await elnino_request_payload('shadowmountplus.elf');
    } catch (error) {
      logger.error(elnino_error_text(error));
    }

    logger.info(`Pausing ${ELNINO_PAYLOAD_PAUSE_MS / 1000} seconds before the next payload...`);
    await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);

    try {
      await elnino_request_payload('nanodns.elf');
    } catch (error) {
      logger.error(elnino_error_text(error));
    }

    logger.info('Automatic payload sender finished.');
  } catch (error) {
    logger.error(`Automatic payload sender failed: ${elnino_error_text(error)}`);
  }
}
//#endregion

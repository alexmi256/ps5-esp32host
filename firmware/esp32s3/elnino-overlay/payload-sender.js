//#region Automatic payload sender
// Repo-owned ElNino overlay: after ElNino succeeds, ask the board to relay the
// bundled payloads through elfldr's HTTP ?uri= loader. The page only makes
// same-origin HTTP requests to the board; no post-boot native calls are made.

const ELNINO_INITIAL_DELAY_MS = 15000;
const ELNINO_PAYLOAD_PAUSE_MS = 10000;
const ELNINO_RELAY_POLL_INTERVAL_MS = 1000;
const ELNINO_RELAY_POLL_TIMEOUT_MS = 60000;
const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];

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

async function elnino_read_relay_status(name) {
  const response = await fetch(
    '/relay-status?file=' + encodeURIComponent(name),
    {cache: 'no-store'}
  );
  if (!response) {
    throw new Error(`Failed to read relay status for ${name}: no response`);
  }
  if (!response.ok) {
    let body = '';
    try {
      body = (await response.text()).trim().slice(0, 512);
    } catch (error) {
      body = '';
    }
    throw new Error(
      `Failed to read relay status for ${name}: HTTP ${response.status}${body ? ': ' + body : ''}`
    );
  }
  try {
    return await response.json();
  } catch (error) {
    throw new Error(
      `Failed to parse relay status for ${name}: ${elnino_error_text(error)}`
    );
  }
}

async function elnino_wait_for_relay(name) {
  const deadline = Date.now() + ELNINO_RELAY_POLL_TIMEOUT_MS;
  let last_error = null;
  for (;;) {
    let status = null;
    try {
      status = await elnino_read_relay_status(name);
      last_error = null;
    } catch (error) {
      last_error = elnino_error_text(error);
    }
    if (status && status.file === name &&
        (status.state === 'done' || status.state === 'error')) {
      const detail = status.detail ? ` detail=${status.detail}` : '';
      const summary = `Relay ${name} ${status.state}: status=${status.status} bytes=${status.bytes}${detail}`;
      if (status.state === 'error') {
        logger.error(summary);
        throw new Error(summary);
      }
      logger.info(summary);
      return status;
    }
    if (Date.now() >= deadline) {
      const reason = last_error ? `: ${last_error}` : '';
      const message =
        `Timed out waiting for relay of ${name} after ${ELNINO_RELAY_POLL_TIMEOUT_MS / 1000} seconds${reason}`;
      logger.error(message);
      throw new Error(message);
    }
    await elnino_sleep(ELNINO_RELAY_POLL_INTERVAL_MS);
  }
}

async function elnino_send_payloads() {
  logger.info('Automatic payload sender starting.');
  try {
    // Auto-send each configured payload in order, waiting for its relay to
    // complete before pausing and moving to the next one. hello_world.elf
    // remains bundled for manual diagnostics only.
    logger.info(
      `Waiting ${ELNINO_INITIAL_DELAY_MS / 1000} seconds after jailbreak success before contacting the board...`
    );
    await elnino_sleep(ELNINO_INITIAL_DELAY_MS);

    for (let index = 0; index < ELNINO_AUTO_PAYLOADS.length; index++) {
      const name = ELNINO_AUTO_PAYLOADS[index];
      try {
        await elnino_request_payload(name);
        await elnino_wait_for_relay(name);
      } catch (error) {
        logger.error(elnino_error_text(error));
      }

      if (index + 1 < ELNINO_AUTO_PAYLOADS.length) {
        // Measure the pause from the payload's elfldr download/spawn
        // completion, not from when the board accepted the queue request.
        logger.info(`Pausing ${ELNINO_PAYLOAD_PAUSE_MS / 1000} seconds before the next payload...`);
        await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);
      }
    }

    logger.info('Automatic payload sender finished.');
  } catch (error) {
    logger.error(`Automatic payload sender failed: ${elnino_error_text(error)}`);
  }
}
//#endregion

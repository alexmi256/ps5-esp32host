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

    // Upstream recommended order: kstuff first, then ShadowMountPlus.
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

    logger.info('Automatic payload sender finished.');
  } catch (error) {
    logger.error(`Automatic payload sender failed: ${elnino_error_text(error)}`);
  }
}
//#endregion

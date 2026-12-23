#pragma once
#include <stddef.h>
#include <stdint.h>

#define PS5_RELAY_PORT 9021
#define PS5_RELAY_MAX_FILE 32

// Extracts and validates the file query parameter from a request URI such as
// "/send-payloads?file=hello_world.elf". The query is parsed as key=value pairs
// (other parameters are ignored), the file value is percent-decoded, and only
// the exact bundled payload names are accepted. Returns 0 and copies the name
// (NUL-terminated) to out on success, -1 on a missing, malformed or disallowed
// name.
int ps5_relay_extract_file(const char *uri, char *out, size_t capacity);

// Builds the raw elfldr HTTP GET request for file:
// GET /?uri=<percent-encoded http://192.168.4.1/payloads/<file>?pipe=0>
// Returns 0 on success and -1 for a disallowed file or short buffer.
int ps5_relay_build_request(const char *file, char *out, size_t capacity);

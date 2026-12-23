#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define PS5_RELAY_PORT 9021
#define PS5_RELAY_MAX_FILE 32
#define PS5_RELAY_STATE_MAX 8
#define PS5_RELAY_DETAIL_MAX 96

typedef struct {
    char file[PS5_RELAY_MAX_FILE];
    char state[PS5_RELAY_STATE_MAX];
    bool connected;
    int status;
    size_t bytes;
    char detail[PS5_RELAY_DETAIL_MAX];
} ps5_relay_status_t;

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

// Parses the HTTP status code from the start of an elfldr response. Returns
// -1 until the accumulated buffer contains a complete numeric status code.
int ps5_relay_parse_http_status(const char *data, size_t length);

// Formats the current relay status as a single-line JSON object:
// {"file":"...","state":"...","connected":true,"status":200,"bytes":N,"detail":""}
// Returns 0 on success and -1 for invalid arguments, an unknown state or a
// short buffer.
int ps5_relay_status_json(const ps5_relay_status_t *status, char *out, size_t capacity);

// Scans an elfldr response for known payload error markers. Returns 1 and copies
// the matched marker to detail on error, 0 when no marker is present.
int ps5_relay_response_find_error(const char *response, size_t length,
                                  char *detail, size_t capacity);

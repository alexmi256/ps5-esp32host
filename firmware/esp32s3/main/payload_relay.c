#include "payload_relay.h"
#include <stdio.h>
#include <string.h>

static const char *const ALLOWED_FILES[] = {
    "hello_world.elf",
    "shadowmountplus.elf",
    "kstuff.elf",
};

static int file_allowed(const char *file, size_t length)
{
    if (length == 0 || length > PS5_RELAY_MAX_FILE) return 0;
    for (size_t i = 0; i < sizeof(ALLOWED_FILES) / sizeof(ALLOWED_FILES[0]); i++) {
        if (strlen(ALLOWED_FILES[i]) == length &&
            !memcmp(file, ALLOWED_FILES[i], length))
            return 1;
    }
    return 0;
}

static int hex_value(unsigned char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

int ps5_relay_extract_file(const char *uri, char *out, size_t capacity)
{
    if (!uri || !out || capacity < 2) return -1;
    static const char PATH[] = "/send-payloads";
    size_t path_length = sizeof(PATH) - 1;
    if (strncmp(uri, PATH, path_length) != 0 || uri[path_length] != '?')
        return -1;

    char decoded[PS5_RELAY_MAX_FILE + 1];
    size_t decoded_length = 0;
    int found = 0;
    const char *param = uri + path_length + 1;
    while (*param && *param != '#') {
        const char *end = param;
        while (*end && *end != '&' && *end != '#') end++;
        const char *equals = memchr(param, '=', (size_t)(end - param));
        size_t name_length = equals ? (size_t)(equals - param) : (size_t)(end - param);
        if (name_length == 4 && !memcmp(param, "file", 4)) {
            if (found || !equals) return -1;
            found = 1;
            decoded_length = 0;
            const char *value = equals + 1;
            while (value < end) {
                unsigned char c = (unsigned char)*value++;
                if (c == '%') {
                    if (end - value < 2) return -1;
                    int high = hex_value((unsigned char)value[0]);
                    int low = hex_value((unsigned char)value[1]);
                    if (high < 0 || low < 0) return -1;
                    value += 2;
                    c = (unsigned char)((high << 4) | low);
                    if (c == 0) return -1;
                }
                if (decoded_length >= PS5_RELAY_MAX_FILE) return -1;
                decoded[decoded_length++] = (char)c;
            }
        }
        if (*end == '&') {
            param = end + 1;
        } else {
            break;
        }
    }
    if (!found || !file_allowed(decoded, decoded_length) ||
        decoded_length + 1 > capacity)
        return -1;
    memcpy(out, decoded, decoded_length);
    out[decoded_length] = 0;
    return 0;
}

static int hex_digit(char *out, size_t capacity, size_t *used, unsigned value)
{
    static const char HEX[] = "0123456789ABCDEF";
    if (*used + 3 >= capacity) return -1;
    out[(*used)++] = '%';
    out[(*used)++] = HEX[(value >> 4) & 0xf];
    out[(*used)++] = HEX[value & 0xf];
    return 0;
}

// RFC 3986 unreserved characters stay literal; everything else is encoded.
static int percent_encode(const char *input, char *out, size_t capacity)
{
    size_t used = 0;
    for (const unsigned char *p = (const unsigned char *)input; *p; p++) {
        unsigned char c = *p;
        int unreserved = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                         (c >= '0' && c <= '9') || c == '-' || c == '.' ||
                         c == '_' || c == '~';
        if (unreserved) {
            if (used + 2 > capacity) return -1;
            out[used++] = (char)c;
        } else if (hex_digit(out, capacity, &used, c) != 0) {
            return -1;
        }
    }
    if (used >= capacity) return -1;
    out[used] = 0;
    return 0;
}

int ps5_relay_build_request(const char *file, char *out, size_t capacity)
{
    if (!file || !out || capacity == 0 ||
        !file_allowed(file, strlen(file)))
        return -1;
    char target[128];
    int target_length = snprintf(target, sizeof(target),
                                 "http://192.168.4.1/payloads/%s?pipe=0", file);
    if (target_length < 0 || (size_t)target_length >= sizeof(target)) return -1;

    char encoded[256];
    if (percent_encode(target, encoded, sizeof(encoded)) != 0) return -1;

    int length = snprintf(out, capacity,
                          "GET /?uri=%s HTTP/1.1\r\n"
                          "Host: 127.0.0.1:%d\r\n"
                          "Connection: close\r\n"
                          "\r\n",
                          encoded, PS5_RELAY_PORT);
    if (length < 0 || (size_t)length >= capacity) return -1;
    return 0;
}

int ps5_relay_parse_http_status(const char *data, size_t length)
{
    if (!data || length < 12 || strncmp(data, "HTTP/", 5) != 0) return -1;
    const char *space = memchr(data, ' ', length);
    if (!space || (size_t)(data + length - space) < 4) return -1;
    int code = 0;
    for (int i = 1; i <= 3; i++) {
        if (space[i] < '0' || space[i] > '9') return -1;
        code = code * 10 + (space[i] - '0');
    }
    return code;
}

static int append_literal(char *out, size_t capacity, size_t *used,
                          const char *text)
{
    size_t length = strlen(text);
    if (length >= capacity || *used > capacity - length - 1) return -1;
    memcpy(out + *used, text, length);
    *used += length;
    out[*used] = 0;
    return 0;
}

static int append_json_string(char *out, size_t capacity, size_t *used,
                              const char *value)
{
    if (!value) value = "";
    if (append_literal(out, capacity, used, "\"") != 0) return -1;
    for (const unsigned char *p = (const unsigned char *)value; *p; p++) {
        char escaped[8];
        const char *piece = NULL;
        size_t piece_length = 0;
        if (*p == '"') {
            piece = "\\\"";
            piece_length = 2;
        } else if (*p == '\\') {
            piece = "\\\\";
            piece_length = 2;
        } else if (*p == '\n') {
            piece = "\\n";
            piece_length = 2;
        } else if (*p == '\r') {
            piece = "\\r";
            piece_length = 2;
        } else if (*p == '\t') {
            piece = "\\t";
            piece_length = 2;
        } else if (*p < 0x20) {
            int length = snprintf(escaped, sizeof(escaped), "\\u%04x", (unsigned)*p);
            if (length < 0 || (size_t)length >= sizeof(escaped)) return -1;
            piece = escaped;
            piece_length = (size_t)length;
        } else {
            if (*used + 2 > capacity) return -1;
            out[(*used)++] = (char)*p;
            out[*used] = 0;
            continue;
        }
        if (append_literal(out, capacity, used, piece) != 0 ||
            piece_length == 0)
            return -1;
    }
    return append_literal(out, capacity, used, "\"");
}

static int relay_state_valid(const char *state)
{
    if (!state) return 0;
    return !strcmp(state, "idle") || !strcmp(state, "running") ||
           !strcmp(state, "done") || !strcmp(state, "error");
}

int ps5_relay_status_json(const ps5_relay_status_t *status, char *out,
                          size_t capacity)
{
    if (!status || !out || capacity == 0 ||
        !relay_state_valid(status->state))
        return -1;
    out[0] = 0;
    size_t used = 0;
    char number[96];
    if (append_literal(out, capacity, &used, "{\"file\":") != 0 ||
        append_json_string(out, capacity, &used, status->file) != 0 ||
        append_literal(out, capacity, &used, ",\"state\":") != 0 ||
        append_json_string(out, capacity, &used, status->state) != 0 ||
        append_literal(out, capacity, &used, ",\"connected\":") != 0 ||
        append_literal(out, capacity, &used, status->connected ? "true" : "false") != 0)
        return -1;
    int length = snprintf(number, sizeof(number), ",\"status\":%d,\"bytes\":%zu,\"detail\":",
                          status->status, status->bytes);
    if (length < 0 || (size_t)length >= sizeof(number) ||
        append_literal(out, capacity, &used, number) != 0 ||
        append_json_string(out, capacity, &used, status->detail) != 0 ||
        append_literal(out, capacity, &used, "}") != 0)
        return -1;
    return 0;
}

int ps5_relay_response_find_error(const char *response, size_t length,
                                  char *detail, size_t capacity)
{
    static const char *const MARKERS[] = {
        "[elfldr.elf] Error",
        "Error reading URI payload",
    };
    if (!response) return 0;
    for (size_t i = 0; i < sizeof(MARKERS) / sizeof(MARKERS[0]); i++) {
        size_t marker_length = strlen(MARKERS[i]);
        if (marker_length > length) continue;
        for (size_t offset = 0; offset + marker_length <= length; offset++) {
            if (!memcmp(response + offset, MARKERS[i], marker_length)) {
                if (detail && capacity) {
                    size_t copy = marker_length < capacity - 1 ? marker_length : capacity - 1;
                    memcpy(detail, MARKERS[i], copy);
                    detail[copy] = 0;
                }
                return 1;
            }
        }
    }
    return 0;
}

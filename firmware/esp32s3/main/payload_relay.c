#include "payload_relay.h"
#include <stdio.h>
#include <string.h>

static const char *const ALLOWED_FILES[] = {
    "hello_world.elf",
    "shadowmountplus.elf",
    "kstuff.elf",
    "nanodns.elf",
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

int ps5_relay_extract_file(const char *uri, char *out, size_t capacity)
{
    if (!uri || !out || capacity < 2) return -1;
    static const char PREFIX[] = "/send-payloads?file=";
    size_t prefix_length = sizeof(PREFIX) - 1;
    if (strncmp(uri, PREFIX, prefix_length) != 0) return -1;
    const char *file = uri + prefix_length;
    size_t length = strlen(file);
    if (length >= capacity || !file_allowed(file, length)) return -1;
    memcpy(out, file, length);
    out[length] = 0;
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

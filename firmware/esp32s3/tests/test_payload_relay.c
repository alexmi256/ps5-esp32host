#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "payload_relay.h"

int main(void)
{
    static const char *const allowed[] = {
        "hello_world.elf", "shadowmountplus.elf", "kstuff.elf", "nanodns.elf",
    };
    char out[64];
    for (size_t i = 0; i < sizeof(allowed) / sizeof(allowed[0]); i++) {
        char uri[96];
        snprintf(uri, sizeof(uri), "/send-payloads?file=%s", allowed[i]);
        memset(out, 'x', sizeof(out));
        assert(ps5_relay_extract_file(uri, out, sizeof(out)) == 0);
        assert(strcmp(out, allowed[i]) == 0);
    }

    static const char *const bad_uris[] = {
        "", "/send-payloads", "/send-payloads?", "/send-payloads?file=",
        "/send-payloads?file=../hello_world.elf",
        "/send-payloads?file=/hello_world.elf",
        "/send-payloads?file=hello_world.elf/",
        "/send-payloads?file=hello_world.elf?pipe=0",
        "/send-payloads?file=hello_world.elf%00",
        "/send-payloads?file=HELLO_WORLD.ELF",
        "/send-payloads?file=hello_world.elf&x=1",
        "/send-payloads?other=hello_world.elf",
        "/send-payloads?file=elfldr-ps5-1360.elf",
        "/send-payloads?file=payloads/hello_world.elf",
        "/send-payloads?file=hello_world.elf\n",
        "/send-payloads?file=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "/other?file=hello_world.elf",
    };
    for (size_t i = 0; i < sizeof(bad_uris) / sizeof(bad_uris[0]); i++) {
        memset(out, 'x', sizeof(out));
        assert(ps5_relay_extract_file(bad_uris[i], out, sizeof(out)) == -1);
        assert(out[0] == 'x');
    }
    assert(ps5_relay_extract_file("/send-payloads?file=hello_world.elf", out, 14) == -1);
    assert(ps5_relay_extract_file(NULL, out, sizeof(out)) == -1);
    assert(ps5_relay_extract_file("/send-payloads?file=hello_world.elf", NULL, 32) == -1);

    const char *expected_hello =
        "GET /?uri=http%3A%2F%2F192.168.4.1%2Fpayloads%2Fhello_world.elf%3Fpipe%3D0 "
        "HTTP/1.1\r\n"
        "Host: 127.0.0.1:9021\r\n"
        "Connection: close\r\n"
        "\r\n";
    const char *expected_shadow =
        "GET /?uri=http%3A%2F%2F192.168.4.1%2Fpayloads%2Fshadowmountplus.elf%3Fpipe%3D0 "
        "HTTP/1.1\r\n"
        "Host: 127.0.0.1:9021\r\n"
        "Connection: close\r\n"
        "\r\n";
    char request[512];
    assert(ps5_relay_build_request("hello_world.elf", request, sizeof(request)) == 0);
    assert(strcmp(request, expected_hello) == 0);
    assert(strstr(request, "User-Agent") == NULL);
    assert(ps5_relay_build_request("shadowmountplus.elf", request, sizeof(request)) == 0);
    assert(strcmp(request, expected_shadow) == 0);

    assert(ps5_relay_build_request("../hello_world.elf", request, sizeof(request)) == -1);
    assert(ps5_relay_build_request("hello_world.elf", request,
                                   strlen(expected_hello)) == -1);
    assert(ps5_relay_build_request("hello_world.elf", NULL, 0) == -1);
    assert(ps5_relay_build_request(NULL, request, sizeof(request)) == -1);
    puts("Payload relay query validation and elfldr ?uri= request checks passed.");
    return 0;
}

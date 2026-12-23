#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "payload_relay.h"

int main(void)
{
    static const char *const allowed[] = {
        "hello_world.elf", "shadowmountplus.elf", "kstuff.elf",
    };
    char out[64];
    for (size_t i = 0; i < sizeof(allowed) / sizeof(allowed[0]); i++) {
        char uri[96];
        snprintf(uri, sizeof(uri), "/send-payloads?file=%s", allowed[i]);
        memset(out, 'x', sizeof(out));
        assert(ps5_relay_extract_file(uri, out, sizeof(out)) == 0);
        assert(strcmp(out, allowed[i]) == 0);
    }

    struct {
        const char *uri;
        const char *expected;
    } accepted[] = {
        {"/send-payloads?file=hello_world.elf&cache=1", "hello_world.elf"},
        {"/send-payloads?x=1&file=hello_world.elf&y=2", "hello_world.elf"},
        {"/send-payloads?file=hello_world.elf#fragment", "hello_world.elf"},
        {"/send-payloads?file=hello%5Fworld%2Eelf", "hello_world.elf"},
        {"/send-payloads?file=hello%5fworld%2eelf", "hello_world.elf"},
        {"/send-payloads?file=%68%65%6c%6c%6f%5f%77%6f%72%6c%64%2e%65%6c%66",
         "hello_world.elf"},
        {"/send-payloads?file=shadowmountplus%2Eelf&cache=1", "shadowmountplus.elf"},
        {"/send-payloads?file=kstuff%2eelf", "kstuff.elf"},
    };
    for (size_t i = 0; i < sizeof(accepted) / sizeof(accepted[0]); i++) {
        memset(out, 'x', sizeof(out));
        assert(ps5_relay_extract_file(accepted[i].uri, out, sizeof(out)) == 0);
        assert(strcmp(out, accepted[i].expected) == 0);
    }

    static const char *const bad_uris[] = {
        "", "/send-payloads", "/send-payloads?", "/send-payloads?file=",
        "/send-payloads?file=../hello_world.elf",
        "/send-payloads?file=%2E%2E%2Fhello_world.elf",
        "/send-payloads?file=hello_world%2Eelf%2F",
        "/send-payloads?file=/hello_world.elf",
        "/send-payloads?file=hello_world.elf/",
        "/send-payloads?file=hello_world.elf?pipe=0",
        "/send-payloads?file=hello_world.elf%3Fpipe%3D0",
        "/send-payloads?file=hello_world.elf%26x%3D1",
        "/send-payloads?file=hello_world.elf%00",
        "/send-payloads?file=hello_world.elf%",
        "/send-payloads?file=hello_world.elf%2",
        "/send-payloads?file=hello_world.elf%zz",
        "/send-payloads?file=HELLO_WORLD.ELF",
        "/send-payloads?file=%48ELLO_WORLD.ELF",
        "/send-payloads?file=hello_world.elf&file=hello_world.elf",
        "/send-payloads?file=hello_world.elf&file=kstuff.elf",
        "/send-payloads?other=hello_world.elf",
        "/send-payloads?file",
        "/send-payloads?file=elfldr-ps5-1360.elf",
        "/send-payloads?file=nanodns.elf",
        "/send-payloads?flag=1&file=nanodns%2Eelf&x=y",
        "/send-payloads?file=payloads/hello_world.elf",
        "/send-payloads?file=hello_world.elf\n",
        "/send-payloads?file=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "/send-payloads?file=%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61%61",
        "/send-payloads2?file=hello_world.elf",
        "/send-payloads/?file=hello_world.elf",
        "/send-payloads#file=hello_world.elf",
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

    const char *fragmented = "HTTP/1.1 200 OK\r\n\r\nspawned";
    assert(ps5_relay_parse_http_status(fragmented, 3) == -1);
    assert(ps5_relay_parse_http_status(fragmented, 11) == -1);
    assert(ps5_relay_parse_http_status(fragmented, strlen(fragmented)) == 200);
    const char *status_503 = "HTTP/1.1 503 Service Unavailable\r\n";
    assert(ps5_relay_parse_http_status(status_503, strlen(status_503)) == 503);
    assert(ps5_relay_parse_http_status("junk", 4) == -1);
    assert(ps5_relay_parse_http_status(NULL, 0) == -1);

    ps5_relay_status_t status = {0};
    snprintf(status.file, sizeof(status.file), "%s", "kstuff.elf");
    snprintf(status.state, sizeof(status.state), "%s", "idle");
    status.status = -1;
    char json[256];
    assert(ps5_relay_status_json(&status, json, sizeof(json)) == 0);
    assert(strcmp(json,
                  "{\"file\":\"kstuff.elf\",\"state\":\"idle\",\"connected\":false,"
                  "\"status\":-1,\"bytes\":0,\"detail\":\"\"}") == 0);

    snprintf(status.state, sizeof(status.state), "%s", "done");
    status.connected = true;
    status.status = 200;
    status.bytes = 2071064;
    snprintf(status.detail, sizeof(status.detail), "%s", "ok");
    assert(ps5_relay_status_json(&status, json, sizeof(json)) == 0);
    assert(strcmp(json,
                  "{\"file\":\"kstuff.elf\",\"state\":\"done\",\"connected\":true,"
                  "\"status\":200,\"bytes\":2071064,\"detail\":\"ok\"}") == 0);

    snprintf(status.detail, sizeof(status.detail), "%s", "a\"b\n\\c");
    assert(ps5_relay_status_json(&status, json, sizeof(json)) == 0);
    assert(strstr(json, "\"detail\":\"a\\\"b\\n\\\\c\"") != NULL);
    assert(ps5_relay_status_json(&status, json, 16) == -1);
    assert(ps5_relay_status_json(NULL, json, sizeof(json)) == -1);
    assert(ps5_relay_status_json(&status, NULL, sizeof(json)) == -1);
    snprintf(status.state, sizeof(status.state), "%s", "bogus");
    assert(ps5_relay_status_json(&status, json, sizeof(json)) == -1);
    snprintf(status.state, sizeof(status.state), "%s", "error");

    char detail[64];
    const char *body_ok = "HTTP/1.1 200 OK\r\n\r\nspawned";
    assert(ps5_relay_response_find_error(body_ok, strlen(body_ok), detail,
                                         sizeof(detail)) == 0);
    const char *body_elfldr = "HTTP/1.1 200 OK\r\n\r\n[elfldr.elf] Error: bad uri";
    assert(ps5_relay_response_find_error(body_elfldr, strlen(body_elfldr), detail,
                                         sizeof(detail)) == 1);
    assert(strcmp(detail, "[elfldr.elf] Error") == 0);
    const char *body_uri = "HTTP/1.1 200 OK\r\n\r\nError reading URI payload";
    assert(ps5_relay_response_find_error(body_uri, strlen(body_uri), detail,
                                         sizeof(detail)) == 1);
    assert(strcmp(detail, "Error reading URI payload") == 0);
    assert(ps5_relay_response_find_error(NULL, 0, detail, sizeof(detail)) == 0);

    puts("Payload relay query validation, status JSON and elfldr error checks passed.");
    return 0;
}

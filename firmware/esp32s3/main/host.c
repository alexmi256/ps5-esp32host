#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_http_server.h"
#include "esp_https_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_spiffs.h"
#include "esp_wifi.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#include "dhcpserver/dhcpserver.h"
#include "dns.h"
#include "payload_relay.h"

static const char *TAG = "ps5_host";
static const uint8_t HOST_IP[] = {192, 168, 4, 1};
static uint8_t station_ipv4[4];
static volatile bool station_ipv4_valid;
extern const unsigned char cert_start[] asm("_binary_server_crt_start");
extern const unsigned char cert_end[] asm("_binary_server_crt_end");
extern const unsigned char key_start[] asm("_binary_server_key_start");
extern const unsigned char key_end[] asm("_binary_server_key_end");

static void dns_task(void *unused)
{
    (void)unused;
    uint8_t query[512], reply[512];
    for (;;) {
        int fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(53),
                                     .sin_addr.s_addr = htonl(INADDR_ANY)};
        if (fd < 0 || bind(fd, (struct sockaddr *)&address, sizeof(address)) != 0) {
            ESP_LOGE(TAG, "DNS socket failed: errno=%d", errno);
            if (fd >= 0) close(fd);
            vTaskDelay(pdMS_TO_TICKS(2000));
            continue;
        }
        ESP_LOGI(TAG, "DNS ready on UDP 53");
        for (;;) {
            struct sockaddr_in peer;
            socklen_t length = sizeof(peer);
            int got = recvfrom(fd, query, sizeof(query), 0, (struct sockaddr *)&peer, &length);
            if (got < 0) break;
            size_t count = ps5_dns_reply(query, got, reply, sizeof(reply), HOST_IP);
            if (count) sendto(fd, reply, count, 0, (struct sockaddr *)&peer, length);
        }
        close(fd);
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

typedef struct {
    uint8_t ipv4[4];
    char file[PS5_RELAY_MAX_FILE];
} payload_relay_args_t;

static portMUX_TYPE relay_status_lock = portMUX_INITIALIZER_UNLOCKED;
static ps5_relay_status_t relay_status = {
    .file = "",
    .state = "idle",
    .connected = false,
    .status = -1,
    .bytes = 0,
    .detail = "",
};

static void relay_status_claim(const char *file, bool *claimed)
{
    taskENTER_CRITICAL(&relay_status_lock);
    *claimed = strcmp(relay_status.state, "running") != 0;
    if (*claimed) {
        snprintf(relay_status.file, sizeof(relay_status.file), "%s", file);
        snprintf(relay_status.state, sizeof(relay_status.state), "running");
        relay_status.connected = false;
        relay_status.status = -1;
        relay_status.bytes = 0;
        relay_status.detail[0] = 0;
    }
    taskEXIT_CRITICAL(&relay_status_lock);
}

static void relay_status_set_connected(bool connected)
{
    taskENTER_CRITICAL(&relay_status_lock);
    relay_status.connected = connected;
    taskEXIT_CRITICAL(&relay_status_lock);
}

static void relay_status_set_http(int status)
{
    taskENTER_CRITICAL(&relay_status_lock);
    relay_status.status = status;
    taskEXIT_CRITICAL(&relay_status_lock);
}

static void relay_status_set_bytes(size_t bytes)
{
    taskENTER_CRITICAL(&relay_status_lock);
    relay_status.bytes = bytes;
    taskEXIT_CRITICAL(&relay_status_lock);
}

static void relay_status_set_error(const char *detail)
{
    taskENTER_CRITICAL(&relay_status_lock);
    snprintf(relay_status.state, sizeof(relay_status.state), "error");
    snprintf(relay_status.detail, sizeof(relay_status.detail), "%s",
             detail ? detail : "");
    taskEXIT_CRITICAL(&relay_status_lock);
}

static void relay_status_set_done(void)
{
    taskENTER_CRITICAL(&relay_status_lock);
    snprintf(relay_status.state, sizeof(relay_status.state), "done");
    relay_status.detail[0] = 0;
    taskEXIT_CRITICAL(&relay_status_lock);
}

static int peer_ipv4(httpd_req_t *request, uint8_t out[4])
{
    int fd = httpd_req_to_sockfd(request);
    if (fd < 0) return -1;
    struct sockaddr_in peer;
    socklen_t length = sizeof(peer);
    if (getpeername(fd, (struct sockaddr *)&peer, &length) != 0 ||
        length < sizeof(peer) || peer.sin_family != AF_INET)
        return -1;
    memcpy(out, &peer.sin_addr.s_addr, 4);
    return 0;
}

static int console_ipv4(httpd_req_t *request, uint8_t out[4], const char **source)
{
    if (peer_ipv4(request, out) == 0) {
        *source = "peer";
        return 0;
    }
    if (station_ipv4_valid) {
        uint8_t candidate[4];
        memcpy(candidate, station_ipv4, sizeof(candidate));
        if (candidate[0] == 192 && candidate[1] == 168 && candidate[2] == 4 &&
            candidate[3] != 0 && candidate[3] != 1) {
            memcpy(out, candidate, sizeof(candidate));
            *source = "station";
            return 0;
        }
    }
    *source = NULL;
    return -1;
}

static void sanitize_uri(const char *uri, char *out, size_t capacity)
{
    size_t used = 0;
    if (!uri) uri = "";
    for (const unsigned char *p = (const unsigned char *)uri;
         *p && used + 1 < capacity && used < 160; p++) {
        unsigned char c = *p;
        out[used++] = (c >= 0x20 && c < 0x7f) ? (char)c : '?';
    }
    out[used] = 0;
}

static int response_status_code(const char *data, size_t length)
{
    if (length < 12 || strncmp(data, "HTTP/", 5) != 0) return -1;
    const char *space = memchr(data, ' ', length);
    if (!space || (size_t)(data + length - space) < 4) return -1;
    int code = 0;
    for (int i = 1; i <= 3; i++) {
        if (space[i] < '0' || space[i] > '9') return -1;
        code = code * 10 + (space[i] - '0');
    }
    return code;
}

static void payload_relay_task(void *context)
{
    payload_relay_args_t *args = context;
    char request[256];
    if (ps5_relay_build_request(args->file, request, sizeof(request)) != 0) {
        ESP_LOGE(TAG, "Relay request too large for %s", args->file);
        relay_status_set_error("Relay request too large");
        goto done;
    }
    ESP_LOGI(TAG, "Relaying %s to console %u.%u.%u.%u:%d via elfldr ?uri=",
             args->file, (unsigned)args->ipv4[0], (unsigned)args->ipv4[1],
             (unsigned)args->ipv4[2], (unsigned)args->ipv4[3], PS5_RELAY_PORT);

    int fd = -1;
    int last_errno = 0;
    for (int attempt = 1; attempt <= 40; attempt++) {
        fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (fd < 0) {
            last_errno = errno;
        } else {
            struct sockaddr_in target = {0};
            target.sin_family = AF_INET;
            target.sin_port = htons(PS5_RELAY_PORT);
            memcpy(&target.sin_addr.s_addr, args->ipv4, 4);
            if (connect(fd, (struct sockaddr *)&target, sizeof(target)) == 0) {
                ESP_LOGI(TAG, "Relay connected to elfldr for %s (attempt %d)",
                         args->file, attempt);
                relay_status_set_connected(true);
                break;
            }
            last_errno = errno;
            close(fd);
            fd = -1;
        }
        if (attempt % 10 == 0)
            ESP_LOGI(TAG, "Still waiting for elfldr on port %d (%d/40)...", PS5_RELAY_PORT, attempt);
        if (attempt < 40) vTaskDelay(pdMS_TO_TICKS(250));
    }
    if (fd < 0) {
        char detail[PS5_RELAY_DETAIL_MAX];
        snprintf(detail, sizeof(detail), "Could not connect to elfldr (errno=%d)",
                 last_errno);
        ESP_LOGE(TAG, "Relay could not connect to elfldr for %s after 40 attempts: errno=%d",
                 args->file, last_errno);
        relay_status_set_error(detail);
        goto done;
    }

    size_t request_length = strlen(request);
    int sent = send(fd, request, request_length, 0);
    if (sent != (int)request_length) {
        char detail[PS5_RELAY_DETAIL_MAX];
        int send_errno = errno;
        snprintf(detail, sizeof(detail), "Send to elfldr failed (sent=%d errno=%d)",
                 sent, send_errno);
        ESP_LOGE(TAG, "Relay send failed for %s: sent=%d errno=%d",
                 args->file, sent, send_errno);
        relay_status_set_error(detail);
        close(fd);
        goto done;
    }

    struct timeval timeout = {.tv_sec = 18, .tv_usec = 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    char response[512];
    char received[1024];
    size_t received_used = 0;
    received[0] = 0;
    size_t total = 0;
    int status = -1;
    int recv_errno = 0;
    bool recv_timeout = false;
    for (;;) {
        int got = recv(fd, response, sizeof(response), 0);
        if (got <= 0) {
            if (got < 0) {
                if (errno == EAGAIN || errno == EWOULDBLOCK)
                    recv_timeout = true;
                else
                    recv_errno = errno;
            }
            break;
        }
        if (total == 0) {
            status = response_status_code(response, (size_t)got);
            relay_status_set_http(status);
        }
        total += (size_t)got;
        relay_status_set_bytes(total);
        size_t room = sizeof(received) - 1 - received_used;
        size_t copy = (size_t)got < room ? (size_t)got : room;
        if (copy) {
            memcpy(received + received_used, response, copy);
            received_used += copy;
            received[received_used] = 0;
        }
    }
    ESP_LOGI(TAG, "Relay finished for %s: HTTP status=%d bytes=%u errno=%d%s",
             args->file, status, (unsigned)total, recv_errno ? recv_errno : errno,
             recv_timeout ? " (receive timeout)" : "");
    close(fd);
    if (recv_errno) {
        char detail[PS5_RELAY_DETAIL_MAX];
        snprintf(detail, sizeof(detail), "Receive from elfldr failed (errno=%d)",
                 recv_errno);
        ESP_LOGE(TAG, "Relay receive failed for %s: errno=%d", args->file,
                 recv_errno);
        relay_status_set_error(detail);
        goto done;
    }
    if (recv_timeout && total == 0) {
        ESP_LOGE(TAG, "Relay timed out waiting for elfldr response for %s",
                 args->file);
        relay_status_set_error("Timed out waiting for elfldr response");
        goto done;
    }

    char error_detail[PS5_RELAY_DETAIL_MAX];
    if (ps5_relay_response_find_error(received, received_used,
                                      error_detail, sizeof(error_detail))) {
        ESP_LOGE(TAG, "Relay reported error for %s: %s", args->file, error_detail);
        relay_status_set_error(error_detail);
        goto done;
    }
    if (status < 0 || status >= 400) {
        char detail[PS5_RELAY_DETAIL_MAX];
        snprintf(detail, sizeof(detail), "elfldr returned HTTP status %d", status);
        ESP_LOGE(TAG, "Relay got unexpected HTTP status for %s: %d", args->file,
                 status);
        relay_status_set_error(detail);
        goto done;
    }
    ESP_LOGI(TAG, "Relay completed for %s", args->file);
    relay_status_set_done();

done:
    free(args);
    vTaskDelete(NULL);
}

static esp_err_t handle_send_payloads(httpd_req_t *request)
{
    char file[PS5_RELAY_MAX_FILE] = {0};
    if (ps5_relay_extract_file(request->uri, file, sizeof(file)) != 0) {
        char safe_uri[160];
        sanitize_uri(request->uri, safe_uri, sizeof(safe_uri));
        char message[224];
        snprintf(message, sizeof(message), "Invalid payload file: %s", safe_uri);
        ESP_LOGW(TAG, "Rejected relay request (400): %s", message);
        return httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, message);
    }
    payload_relay_args_t *args = calloc(1, sizeof(*args));
    if (!args) {
        ESP_LOGE(TAG, "Relay request for %s failed: out of memory", file);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
    }
    const char *source = NULL;
    if (console_ipv4(request, args->ipv4, &source) != 0) {
        free(args);
        ESP_LOGE(TAG, "Relay request for %s failed: no IPv4 peer or DHCP station address", file);
        return httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST,
                                   "No IPv4 peer or DHCP station address");
    }
    ESP_LOGI(TAG, "Console IPv4 for %s: %u.%u.%u.%u (source=%s)", file,
             (unsigned)args->ipv4[0], (unsigned)args->ipv4[1], (unsigned)args->ipv4[2],
             (unsigned)args->ipv4[3], source);
    memcpy(args->file, file, sizeof(args->file));
    uint8_t peer[4];
    memcpy(peer, args->ipv4, sizeof(peer));
    bool claimed = false;
    relay_status_claim(file, &claimed);
    if (!claimed) {
        free(args);
        ESP_LOGW(TAG, "Rejected relay request for %s (409): another relay is running",
                 file);
        httpd_resp_set_status(request, "409 Conflict");
        httpd_resp_set_type(request, "text/plain");
        return httpd_resp_sendstr(request, "relay busy");
    }
    if (xTaskCreate(payload_relay_task, "payload_relay", 4096, args, 5, NULL) != pdPASS) {
        free(args);
        ESP_LOGE(TAG, "Failed to start relay task for %s", file);
        relay_status_set_error("Failed to start relay task");
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Relay task failed");
    }
    ESP_LOGI(TAG, "Queued payload relay for %s from %u.%u.%u.%u", file,
             (unsigned)peer[0], (unsigned)peer[1], (unsigned)peer[2], (unsigned)peer[3]);
    char body[64];
    snprintf(body, sizeof(body), "{\"queued\":\"%s\"}", file);
    httpd_resp_set_type(request, "application/json");
    return httpd_resp_sendstr(request, body);
}

static esp_err_t handle_relay_status(httpd_req_t *request)
{
    ps5_relay_status_t snapshot;
    taskENTER_CRITICAL(&relay_status_lock);
    memcpy(&snapshot, &relay_status, sizeof(snapshot));
    taskEXIT_CRITICAL(&relay_status_lock);
    char body[512];
    if (ps5_relay_status_json(&snapshot, body, sizeof(body)) != 0) {
        ESP_LOGE(TAG, "Failed to format relay status");
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR,
                                   "Status failed");
    }
    httpd_resp_set_type(request, "application/json");
    return httpd_resp_sendstr(request, body);
}

static const char *content_type(const char *path)
{
    const char *extension = strrchr(path, '.');
    if (!extension) return "application/octet-stream";
    if (!strcmp(extension, ".html")) return "text/html; charset=utf-8";
    if (!strcmp(extension, ".js")) return "application/javascript";
    if (!strcmp(extension, ".css")) return "text/css";
    if (!strcmp(extension, ".json")) return "application/json";
    return "application/octet-stream";
}

// elfldr's HTTP URI client requires a Content-Length response header and
// ignores/errors on chunked responses, so payloads are sent in one response
// from a PSRAM buffer while site assets stay chunk-streamed.
static esp_err_t serve_payload_file(httpd_req_t *request, FILE *file, const char *uri)
{
    if (fseek(file, 0, SEEK_END) != 0) {
        fclose(file);
        ESP_LOGE(TAG, "GET %s failed: seek", uri);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Read failed");
    }
    long size = ftell(file);
    if (size <= 0 || fseek(file, 0, SEEK_SET) != 0) {
        fclose(file);
        ESP_LOGE(TAG, "GET %s failed: size=%ld", uri, size);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Read failed");
    }
    char *buffer = heap_caps_malloc((size_t)size, MALLOC_CAP_SPIRAM);
    if (!buffer) buffer = malloc((size_t)size);
    if (!buffer) {
        fclose(file);
        ESP_LOGE(TAG, "GET %s failed: out of memory for %ld bytes", uri, size);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
    }
    size_t got = fread(buffer, 1, (size_t)size, file);
    int read_error = ferror(file);
    fclose(file);
    if (read_error || got != (size_t)size) {
        free(buffer);
        ESP_LOGE(TAG, "GET %s failed: read %u of %ld bytes", uri, (unsigned)got, size);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Read failed");
    }
    ESP_LOGI(TAG, "GET %s (Content-Length %ld from PSRAM)", uri, size);
    httpd_resp_set_type(request, "application/octet-stream");
    esp_err_t result = httpd_resp_send(request, buffer, (size_t)size);
    free(buffer);
    return result;
}

static esp_err_t serve_file(httpd_req_t *request)
{
    char uri[192];
    size_t length = strcspn(request->uri, "?#");
    if (length == 0 || length >= sizeof(uri)) return httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Invalid path");
    memcpy(uri, request->uri, length);
    uri[length] = 0;
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    if (!strncmp(request->uri, "/send-payloads", 14) &&
        (request->uri[14] == '?' || request->uri[14] == '\0'))
        return handle_send_payloads(request);
    if (!strncmp(request->uri, "/relay-status", 13) &&
        (request->uri[13] == '?' || request->uri[13] == '\0'))
        return handle_relay_status(request);
    if (!strcmp(uri, "/document") || !strncmp(uri, "/document/", 10)) {
        httpd_resp_set_status(request, "302 Found");
        httpd_resp_set_hdr(request, "Location", "/");
        return httpd_resp_send(request, NULL, 0);
    }
    if (!strcmp(uri, "/status")) {
        httpd_resp_set_type(request, "application/json");
        return httpd_resp_sendstr(request, "{\"host\":\"PS5-Host\",\"ip\":\"192.168.4.1\",\"dhcp\":true,\"offline\":true}");
    }
    if (!strcmp(uri, "/elnino")) {
        httpd_resp_set_status(request, "302 Found");
        httpd_resp_set_hdr(request, "Location", "/elnino/");
        return httpd_resp_send(request, NULL, 0);
    }
    if (strstr(uri, "..") || strchr(uri, '%') || strchr(uri, '\\'))
        return httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Invalid path");
    const char *relative = !strcmp(uri, "/") ? "/index.html" :
                           !strcmp(uri, "/elnino/") ? "/elnino/index.html" : uri;
    // Only published site assets are exposed; certs are embedded in the app.
    if (strcmp(relative, "/index.html") && strncmp(relative, "/src/", 5) &&
        strncmp(relative, "/offsets/", 9) && strncmp(relative, "/payloads/", 10) &&
        strncmp(relative, "/elnino/", 8))
        return httpd_resp_send_err(request, HTTPD_404_NOT_FOUND, "Not found");
    char path[208];
    snprintf(path, sizeof(path), "/web%s", relative);
    FILE *file = fopen(path, "rb");
    if (!file) return httpd_resp_send_err(request, HTTPD_404_NOT_FOUND, "File not found");
    if (!strncmp(relative, "/payloads/", 10))
        return serve_payload_file(request, file, uri);
    httpd_resp_set_type(request, content_type(path));
    ESP_LOGI(TAG, "GET %s", uri);
    char *buffer = malloc(8192);
    if (!buffer) {
        fclose(file);
        return httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
    }
    esp_err_t result = ESP_OK;
    size_t got;
    while ((got = fread(buffer, 1, 8192, file)) > 0) {
        result = httpd_resp_send_chunk(request, buffer, got);
        if (result != ESP_OK) break;
    }
    if (ferror(file)) result = ESP_FAIL;
    free(buffer);
    fclose(file);
    if (result != ESP_OK) return ESP_FAIL;
    return httpd_resp_send_chunk(request, NULL, 0);
}

static void start_servers(void)
{
    httpd_handle_t http = NULL, https = NULL;
    httpd_config_t plain = HTTPD_DEFAULT_CONFIG();
    plain.server_port = 80;
    plain.ctrl_port = 32768;
    plain.max_open_sockets = 3;
    plain.lru_purge_enable = true;
    plain.uri_match_fn = httpd_uri_match_wildcard;
    plain.stack_size = 6144;
    plain.send_wait_timeout = 20;
    httpd_uri_t route = {.uri = "/*", .method = HTTP_GET, .handler = serve_file};
    ESP_ERROR_CHECK(httpd_start(&http, &plain));
    ESP_ERROR_CHECK(httpd_register_uri_handler(http, &route));

    httpd_ssl_config_t secure = HTTPD_SSL_CONFIG_DEFAULT();
    secure.httpd.ctrl_port = 32769;
    secure.httpd.max_open_sockets = 4;
    secure.httpd.lru_purge_enable = true;
    secure.httpd.uri_match_fn = httpd_uri_match_wildcard;
    secure.httpd.stack_size = 8192;
    secure.httpd.send_wait_timeout = 20;
    secure.servercert = cert_start;
    secure.servercert_len = cert_end - cert_start;
    secure.prvtkey_pem = key_start;
    secure.prvtkey_len = key_end - key_start;
    secure.port_secure = 443;
    ESP_ERROR_CHECK(httpd_ssl_start(&https, &secure));
    ESP_ERROR_CHECK(httpd_register_uri_handler(https, &route));
    ESP_LOGI(TAG, "HTTP :80 and HTTPS :443 ready");
}

static void network_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == IP_EVENT && id == IP_EVENT_AP_STAIPASSIGNED) {
        ip_event_ap_staipassigned_t *event = data;
        ESP_LOGI(TAG, "DHCP assigned " IPSTR, IP2STR(&event->ip));
        // esp_ip4_addr_t.addr is network byte order, matching the raw bytes
        // copied from sockaddr_in.sin_addr.s_addr for the relay target.
        station_ipv4_valid = false;
        memcpy(station_ipv4, &event->ip.addr, sizeof(station_ipv4));
        station_ipv4_valid = true;
    }
}

static void start_access_point(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_t *ap = esp_netif_create_default_wifi_ap();
    assert(ap);
    // Configure the built-in DHCP server before WIFI_EVENT_AP_START starts it.
    esp_err_t stopped = esp_netif_dhcps_stop(ap);
    if (stopped != ESP_OK && stopped != ESP_ERR_ESP_NETIF_DHCP_ALREADY_STOPPED) ESP_ERROR_CHECK(stopped);
    esp_netif_ip_info_t ip = {0};
    esp_netif_set_ip4_addr(&ip.ip, 192, 168, 4, 1);
    esp_netif_set_ip4_addr(&ip.gw, 192, 168, 4, 1);
    esp_netif_set_ip4_addr(&ip.netmask, 255, 255, 255, 0);
    ESP_ERROR_CHECK(esp_netif_set_ip_info(ap, &ip));
    esp_netif_dns_info_t dns = {.ip.type = ESP_IPADDR_TYPE_V4};
    dns.ip.u_addr.ip4.addr = ip.ip.addr;
    dhcps_offer_t offer = OFFER_DNS;
    ESP_ERROR_CHECK(esp_netif_dhcps_option(ap, ESP_NETIF_OP_SET, ESP_NETIF_DOMAIN_NAME_SERVER, &offer, sizeof(offer)));
    ESP_ERROR_CHECK(esp_netif_set_dns_info(ap, ESP_NETIF_DNS_MAIN, &dns));
    uint32_t lease_minutes = 120;
    ESP_ERROR_CHECK(esp_netif_dhcps_option(ap, ESP_NETIF_OP_SET, ESP_NETIF_IP_ADDRESS_LEASE_TIME, &lease_minutes, sizeof(lease_minutes)));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_AP_STAIPASSIGNED, network_event, NULL));
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    const char *ssid = CONFIG_PS5_AP_SSID, *password = CONFIG_PS5_AP_PASSWORD;
    if (strlen(ssid) == 0 || strlen(ssid) > 32 || strlen(password) < 8 || strlen(password) > 63) {
        ESP_LOGE(TAG, "Invalid SSID/password length; fix menuconfig");
        abort();
    }
    wifi_config_t wifi = {.ap = {.channel = CONFIG_PS5_AP_CHANNEL, .max_connection = 4,
                                 .authmode = WIFI_AUTH_WPA2_PSK, .pmf_cfg.required = false}};
    memcpy(wifi.ap.ssid, ssid, strlen(ssid));
    wifi.ap.ssid_len = strlen(ssid);
    memcpy(wifi.ap.password, password, strlen(password));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &wifi));
    // Re-arm DHCP after stopping it for configuration. While the interface is
    // down this sets INIT, so AP_START starts the server with our DNS options.
    ESP_ERROR_CHECK(esp_netif_dhcps_start(ap));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_LOGI(TAG, "Wi-Fi '%s': DHCP, gateway and DNS at 192.168.4.1 (offline)", ssid);
}

void app_main(void)
{
    esp_err_t result = nvs_flash_init();
    if (result == ESP_ERR_NVS_NO_FREE_PAGES || result == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        result = nvs_flash_init();
    }
    ESP_ERROR_CHECK(result);
    esp_vfs_spiffs_conf_t filesystem = {.base_path = "/web", .partition_label = "web",
                                      .max_files = 6, .format_if_mount_failed = false};
    ESP_ERROR_CHECK(esp_vfs_spiffs_register(&filesystem));
    size_t total, used;
    ESP_ERROR_CHECK(esp_spiffs_info("web", &total, &used));
    ESP_LOGI(TAG, "Web filesystem: %u / %u bytes", (unsigned)used, (unsigned)total);
    start_access_point();
    if (xTaskCreate(dns_task, "dns", 4096, NULL, 5, NULL) != pdPASS) abort();
    start_servers();
    ESP_LOGI(TAG, "Ready. Connect PS5 with automatic IP and DNS, then open User's Guide.");
}

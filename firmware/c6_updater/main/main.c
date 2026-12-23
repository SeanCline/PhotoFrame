// SPDX-License-Identifier: MIT
//
// Runs on the ESP32-P4 in place of CircuitPython, once, to replace the
// ESP32-C6's ESP-Hosted firmware over the board's own wiring. Progress goes to
// the CH340 port at 115200 baud.
//
// The C6 writes the update to its spare partition and checks it before
// switching over, so a failed or interrupted one leaves the old firmware.

#include <stdio.h>
#include <string.h>

#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_event.h"
#include "esp_hosted.h"
#include "esp_hosted_ota.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#define CHUNK 1400  // the C6 takes up to 1500 bytes at a time
#define MAX_TRIES 3

extern const uint8_t image_start[] asm("_binary_network_adapter_bin_start");
extern const uint8_t image_end[] asm("_binary_network_adapter_bin_end");

// Repeated, so that it's there whenever the serial console is opened.
static void finish(const char *result) {
    while (true) {
        printf("\n*** %s ***\n", result);
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}

static void check(const char *what, esp_err_t err) {
    if (err != ESP_OK) {
        static char text[160];
        snprintf(text, sizeof(text), "FAILED: %s (%s). Reset the board to try again.",
            what, esp_err_to_name(err));
        finish(text);
    }
}

// Each update ends in a restart, so one that never takes would repeat forever.
// Flashing this program again clears the count.
static uint8_t count_try(void) {
    nvs_handle_t nvs;
    uint8_t tries = 0;
    check("opening NVS", nvs_open("updater", NVS_READWRITE, &nvs));
    nvs_get_u8(nvs, "tries", &tries);
    tries++;
    check("writing NVS", nvs_set_u8(nvs, "tries", tries));
    check("writing NVS", nvs_commit(nvs));
    nvs_close(nvs);
    return tries;
}

void app_main(void) {
    esp_app_desc_t desc;
    memcpy(&desc, image_start + sizeof(esp_image_header_t) + sizeof(esp_image_segment_header_t),
        sizeof(desc));
    const size_t size = image_end - image_start;
    printf("\nESP32-C6 updater: ESP-Hosted %s, %u bytes\n", desc.version, (unsigned)size);

    check("starting NVS", nvs_flash_init());
    check("starting the event loop", esp_event_loop_create_default());
    check("starting ESP-Hosted", esp_hosted_init());
    check("connecting to the C6", esp_hosted_connect_to_slave());

    esp_hosted_coprocessor_fwver_t ver;
    check("reading the C6's version", esp_hosted_get_coprocessor_fwversion(&ver));
    char current[32];
    snprintf(current, sizeof(current), "%u.%u.%u",
        (unsigned)ver.major1, (unsigned)ver.minor1, (unsigned)ver.patch1);
    printf("The C6 runs ESP-Hosted %s\n", current);

    static char text[160];
    if (strcmp(current, desc.version) == 0) {
        snprintf(text, sizeof(text),
            "DONE: the C6 runs ESP-Hosted %s. Now flash CircuitPython to the ESP32-P4.", current);
        finish(text);
    }
    if (count_try() > MAX_TRIES) {
        snprintf(text, sizeof(text), "FAILED: the C6 still runs ESP-Hosted %s after %d updates.",
            current, MAX_TRIES);
        finish(text);
    }

    printf("Erasing. Keep the power on.\n");
    check("starting the update", esp_hosted_slave_ota_begin());
    static uint8_t chunk[CHUNK];
    unsigned shown = 0;
    for (size_t sent = 0; sent < size;) {
        size_t n = size - sent < CHUNK ? size - sent : CHUNK;
        memcpy(chunk, image_start + sent, n);
        check("sending the update", esp_hosted_slave_ota_write(chunk, n));
        sent += n;
        unsigned percent = sent * 100 / size;
        if (percent / 5 != shown / 5) {
            shown = percent;
            printf("Sent %u%%\n", percent);
        }
    }
    check("finishing the update", esp_hosted_slave_ota_end());
    // Since 2.6.0 the C6 waits to be told to switch. Before that it doesn't
    // know the request, and switches by itself.
    if (ver.major1 > 2 || (ver.major1 == 2 && ver.minor1 >= 6)) {
        check("switching to the update", esp_hosted_slave_ota_activate());
    }

    printf("Sent. Restarting to check the version.\n");
    vTaskDelay(pdMS_TO_TICKS(6000));  // the C6 restarts itself after about 5 s
    esp_restart();
}

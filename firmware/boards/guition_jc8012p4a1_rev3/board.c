// SPDX-License-Identifier: MIT
//
// Guition JC8012P4A1 (photo frame build).

#include "supervisor/board.h"
#include "esp_ldo_regulator.h"

static esp_ldo_channel_handle_t sd_io_ldo;

void board_init(void) {
    // Keep the rail acquired across simulated deep-sleep wakes.
    if (sd_io_ldo != NULL) {
        return;
    }
    // The microSD slot's I/O bank (GPIO39-44, VDDPST_5) and its pull-ups run
    // from LDO channel 4. sdioio does not enable it, so without this the card
    // never answers. (The DSI PHY's channel 3 is handled by mipidsi.)
    const esp_ldo_channel_config_t config = {
        .chan_id = 4,
        .voltage_mv = 3300,
    };
    ESP_ERROR_CHECK(esp_ldo_acquire_channel(&config, &sd_io_ldo));
}

// Use the MP_WEAK supervisor/shared/board.c versions of routines not defined here.

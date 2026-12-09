// SPDX-License-Identifier: MIT
//
// Guition JC8012P4A1 (photo frame build, ESP32-P4 v3.x).

#pragma once

#define MICROPY_HW_BOARD_NAME       "Guition JC8012P4A1 (P4 v3)"
#define MICROPY_HW_MCU_NAME         "ESP32P4"

#define CIRCUITPY_BOOT_BUTTON       (&pin_GPIO35)

// UART0 goes to the CH340C USB-serial port.
#define DEFAULT_UART_BUS_RX         (&pin_GPIO38)
#define DEFAULT_UART_BUS_TX         (&pin_GPIO37)

// Touch (GSL3680) and RTC (RX8025T) share this bus; it has 5.1k pull-ups.
#define DEFAULT_I2C_BUS_SCL         (&pin_GPIO8)
#define DEFAULT_I2C_BUS_SDA         (&pin_GPIO7)

#define CIRCUITPY_USB_HOST_INSTANCE 0

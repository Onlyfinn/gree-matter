#ifndef GREE_UART_FRAME_H
#define GREE_UART_FRAME_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define GREE_UART_MAX_FRAME_SIZE 56

/* Validate one complete frame. This function performs no hardware I/O. */
bool gree_uart_frame_valid(const uint8_t *frame, size_t size);

#ifdef __cplusplus
}
#endif

#endif

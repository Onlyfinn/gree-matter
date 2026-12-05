#include "gree_uart_frame.h"

bool gree_uart_frame_valid(const uint8_t *frame, size_t size)
{
    const size_t header_size = 3;
    if (!frame || size <= header_size || size > GREE_UART_MAX_FRAME_SIZE) {
        return false;
    }

    if (frame[0] != 0x7e || frame[1] != 0x7e || frame[2] != size - header_size) {
        return false;
    }

    uint8_t checksum = 0;
    for (size_t index = 2; index < size - 1; ++index) {
        checksum = (uint8_t)(checksum + frame[index]);
    }
    return checksum == frame[size - 1];
}

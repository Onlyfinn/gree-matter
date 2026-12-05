#include "gree_uart_frame.h"

#ifdef GREE_FREESTANDING_TEST
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
#else
#include <assert.h>
#endif

int test_uart_frame(void)
{
    uint8_t sample[] = {0x7e, 0x7e, 3, 0xa0, 0x80, 0x23};
    assert(gree_uart_frame_valid(sample, sizeof(sample)));
    assert(!gree_uart_frame_valid(NULL, sizeof(sample)));
    assert(!gree_uart_frame_valid(sample, sizeof(sample) - 1));
    sample[1] = 0x7d;
    assert(!gree_uart_frame_valid(sample, sizeof(sample)));
    sample[1] = 0x7e;
    sample[2] = 2;
    assert(!gree_uart_frame_valid(sample, sizeof(sample)));
    sample[2] = 3;
    sample[5] = 0x24;
    assert(!gree_uart_frame_valid(sample, sizeof(sample)));

    uint8_t limit[GREE_UART_MAX_FRAME_SIZE + 1] = {0x7e, 0x7e, 53};
    limit[GREE_UART_MAX_FRAME_SIZE - 1] = 53;
    assert(gree_uart_frame_valid(limit, GREE_UART_MAX_FRAME_SIZE));
    limit[2] = 54;
    limit[GREE_UART_MAX_FRAME_SIZE - 1] = 0;
    limit[GREE_UART_MAX_FRAME_SIZE] = 54;
    assert(!gree_uart_frame_valid(limit, sizeof(limit)));

    return 0;
}

#ifndef GREE_FREESTANDING_TEST
int main(void)
{
    return test_uart_frame();
}
#endif

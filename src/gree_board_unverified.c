#include "gree_board_port.h"

/* Intentionally inert while the actual Gree bus and board revision are unknown. */
bool gree_board_init(void)
{
    return false;
}

bool gree_board_read(GreeBoardReading *reading)
{
    (void)reading;
    return false;
}

bool gree_board_write(const GreeStockUpdate *update, uint32_t expected_revision)
{
    (void)update;
    (void)expected_revision;
    return false;
}

#include "gree_board_port.h"

/* Intentionally inert while the actual Gree bus and board revision are unknown. */
bool gree_board_init(void)
{
    return false;
}

bool gree_board_read(GreeSnapshot *snapshot)
{
    (void)snapshot;
    return false;
}

bool gree_board_write(const GreeRequest *request)
{
    (void)request;
    return false;
}

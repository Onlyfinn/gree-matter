#ifndef GREE_BOARD_PORT_H
#define GREE_BOARD_PORT_H

#include "gree_climate.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Implement these three functions for the confirmed display-board revision.
 * The port must use bounded I/O. Read returns true only for a complete status
 * report from the AC. Write performs one request; the caller checks readback.
 * The driver serializes the calls outside the Matter stack lock.
 */
bool gree_board_init(void);
bool gree_board_read(GreeSnapshot *snapshot);
bool gree_board_write(const GreeRequest *request);

#ifdef __cplusplus
}
#endif

#endif

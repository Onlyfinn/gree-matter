#ifndef GREE_BOARD_PORT_H
#define GREE_BOARD_PORT_H

#include "gree_climate.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    GreeSnapshot snapshot;
    uint32_t revision;
    bool stock_integer_celsius; /* Confirmed by the port before writing SetTem. */
} GreeBoardReading;

typedef enum {
    GREE_STOCK_POW = 0,
    GREE_STOCK_MOD = 1,
    GREE_STOCK_SET_TEM = 2,
} GreeStockProperty;

typedef struct {
    GreeStockProperty property;
    uint8_t value;
} GreeStockField;

typedef struct {
    GreeStockField fields[2];
    uint8_t count;
} GreeStockUpdate;

typedef struct {
    bool powered;
    GreeMode mode;
    bool has_room_temp;
    int16_t room_centi_c;
    int16_t cooling_target_centi_c;
    int16_t heating_target_centi_c;
} GreeMatterView;

/*
 * Use bounded I/O. A successful read supplies a complete snapshot and an
 * opaque revision. The original controller must advance it on changes to
 * power, mode, antifrost or target, including changes from EWPE and the remote.
 * The port checks the revision, including changes to temperature encoding,
 * and admits all fields in one serialized operation on the original controller.
 * The caller neither changes the unit nor retries an unconfirmed update.
 */
bool gree_board_init(void);
bool gree_board_read(GreeBoardReading *reading);
bool gree_board_write(const GreeStockUpdate *update, uint32_t expected_revision);

/* Update the published view from verified reads. NULL request means refresh. */
void gree_board_synchronize(GreeMatterView *view, const GreeRequest *request);

#ifdef __cplusplus
}
#endif

#endif

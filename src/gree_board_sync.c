#include "gree_board_port.h"

static void update_view(GreeMatterView *view, const GreeSnapshot *snapshot)
{
    view->powered = snapshot->powered;
    view->mode = snapshot->powered ? snapshot->mode : GREE_MODE_UNKNOWN;
    view->has_room_temp = snapshot->has_room_temp;
    view->room_centi_c = snapshot->room_centi_c;
    if (!snapshot->has_target || snapshot->antifrost ||
        !gree_target_is_valid(snapshot->target_centi_c)) {
        return;
    }

    switch (snapshot->mode) {
    case GREE_MODE_COOL:
        view->cooling_target_centi_c = snapshot->target_centi_c;
        break;
    case GREE_MODE_HEAT:
        view->heating_target_centi_c = snapshot->target_centi_c;
        break;
    default:
        break;
    }
}

static GreeStockUpdate stock_update(const GreeBoardReading *reading, const GreeRequest *request)
{
    /* gree_decide has already checked the mode and setpoint for this request. */
    static const uint8_t stock_modes[] = {
        [GREE_MODE_AUTO] = 0, [GREE_MODE_COOL] = 1, [GREE_MODE_DRY] = 2,
        [GREE_MODE_FAN] = 3, [GREE_MODE_HEAT] = 4,
    };
    GreeStockUpdate update = {0};
    switch (request->operation) {
    case GREE_WRITE_POWER:
        update.fields[update.count++] = (GreeStockField) {GREE_STOCK_POW, request->power};
        break;
    case GREE_WRITE_MODE:
        if (!reading->snapshot.powered) {
            update.fields[update.count++] = (GreeStockField) {GREE_STOCK_POW, 1};
        }
        update.fields[update.count++] = (GreeStockField) {GREE_STOCK_MOD, stock_modes[request->mode]};
        break;
    case GREE_WRITE_COOLING_TARGET:
    case GREE_WRITE_HEATING_TARGET:
        if (reading->stock_integer_celsius) {
            update.fields[update.count++] =
                (GreeStockField) {GREE_STOCK_SET_TEM, (uint8_t)(request->target_centi_c / 100)};
        }
        break;
    }
    return update;
}

void gree_board_synchronize(GreeMatterView *view, const GreeRequest *request)
{
    GreeBoardReading reading;
    if (!gree_board_read(&reading)) {
        view->has_room_temp = false;
        return;
    }

    update_view(view, &reading.snapshot);
    if (!request || gree_decide(&reading.snapshot, request) != GREE_REQUEST_SEND) {
        return;
    }

    const GreeStockUpdate update = stock_update(&reading, request);
    if (update.count == 0) {
        return;
    }

    /* A lost acknowledgement and a rejected write both require a fresh read. */
    gree_board_write(&update, reading.revision);
    if (gree_board_read(&reading)) {
        update_view(view, &reading.snapshot);
    } else {
        view->has_room_temp = false;
    }
}

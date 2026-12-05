#include "gree_climate.h"

static bool supported_mode(GreeMode mode)
{
    switch (mode) {
    case GREE_MODE_AUTO:
    case GREE_MODE_COOL:
    case GREE_MODE_DRY:
    case GREE_MODE_FAN:
    case GREE_MODE_HEAT:
        return true;
    case GREE_MODE_UNKNOWN:
        return false;
    }
    return false;
}

bool gree_target_is_valid(int16_t target)
{
    return target >= GREE_MIN_CENTI_C && target <= GREE_MAX_CENTI_C && target % 100 == 0;
}

GreeDecision gree_decide(const GreeSnapshot *live, const GreeRequest *request)
{
    if (!live || !request) {
        return GREE_REQUEST_INVALID;
    }
    switch (request->operation) {
    case GREE_WRITE_POWER:
        if (request->power && !supported_mode(live->mode)) {
            return GREE_REQUEST_INVALID;
        }
        return live->powered == request->power ? GREE_REQUEST_NO_CHANGE : GREE_REQUEST_SEND;
    case GREE_WRITE_MODE:
        if (!supported_mode(request->mode)) {
            return GREE_REQUEST_INVALID;
        }
        return live->powered && live->mode == request->mode ? GREE_REQUEST_NO_CHANGE : GREE_REQUEST_SEND;
    case GREE_WRITE_COOLING_TARGET:
    case GREE_WRITE_HEATING_TARGET: {
        const GreeMode required = request->operation == GREE_WRITE_COOLING_TARGET ?
            GREE_MODE_COOL : GREE_MODE_HEAT;
        if (!live->powered || live->mode != required || live->antifrost ||
            !gree_target_is_valid(request->target_centi_c)) {
            return GREE_REQUEST_INVALID;
        }
        return live->has_target && live->target_centi_c == request->target_centi_c ?
            GREE_REQUEST_NO_CHANGE : GREE_REQUEST_SEND;
    }
    }
    return GREE_REQUEST_INVALID;
}

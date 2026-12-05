#ifndef GREE_CLIMATE_H
#define GREE_CLIMATE_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define GREE_MIN_CENTI_C 1600
#define GREE_MAX_CENTI_C 3000

typedef enum {
    GREE_MODE_UNKNOWN,
    GREE_MODE_AUTO,
    GREE_MODE_COOL,
    GREE_MODE_DRY,
    GREE_MODE_FAN,
    GREE_MODE_HEAT,
} GreeMode;

typedef struct {
    bool powered;
    GreeMode mode; /* Last mode retained by the unit, including while switched off. */
    bool antifrost;
    bool has_target;
    int16_t target_centi_c;
    bool has_room_temp;
    int16_t room_centi_c;
} GreeSnapshot;

typedef enum {
    GREE_WRITE_POWER,
    GREE_WRITE_MODE,
    GREE_WRITE_COOLING_TARGET,
    GREE_WRITE_HEATING_TARGET,
} GreeOperation;

typedef struct {
    GreeOperation operation;
    bool power;
    GreeMode mode;
    int16_t target_centi_c;
} GreeRequest;

typedef enum {
    GREE_REQUEST_INVALID,
    GREE_REQUEST_NO_CHANGE,
    GREE_REQUEST_SEND,
} GreeDecision;

GreeDecision gree_decide(const GreeSnapshot *live, const GreeRequest *request);
bool gree_target_is_valid(int16_t target_centi_c);

#ifdef __cplusplus
}
#endif

#endif

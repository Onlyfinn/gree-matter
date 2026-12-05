#include "gree_board_port.h"

#include <stddef.h>

#ifdef GREE_FREESTANDING_TEST
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
#else
#include <assert.h>
#include <stdio.h>
#endif

int test_climate(void)
{
    GreeSnapshot live = {
        .powered = true, .mode = GREE_MODE_COOL, .has_target = true, .target_centi_c = 2200,
    };
    GreeRequest set_cool = {.operation = GREE_WRITE_COOLING_TARGET, .target_centi_c = 1000};
    GreeRequest set_heat = {.operation = GREE_WRITE_HEATING_TARGET, .target_centi_c = 2100};
    GreeRequest power = {.operation = GREE_WRITE_POWER, .power = true};
    GreeRequest mode = {.operation = GREE_WRITE_MODE, .mode = GREE_MODE_HEAT};

    assert(gree_decide(NULL, &power) == GREE_REQUEST_INVALID);
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_INVALID);
    set_cool.target_centi_c = 800;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_INVALID);
    set_cool.target_centi_c = 1650;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_INVALID);
    set_cool.target_centi_c = 3100;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_INVALID);
    set_cool.target_centi_c = 1600;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_SEND);
    set_cool.target_centi_c = 3000;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_SEND);
    set_cool.target_centi_c = 2200;
    assert(gree_decide(&live, &set_cool) == GREE_REQUEST_NO_CHANGE);
    assert(gree_decide(&live, &set_heat) == GREE_REQUEST_INVALID);
    assert(gree_decide(&live, &mode) == GREE_REQUEST_SEND);
    assert(gree_decide(&live, &power) == GREE_REQUEST_NO_CHANGE);

    live.mode = GREE_MODE_HEAT;
    live.antifrost = true;
    assert(gree_decide(&live, &set_heat) == GREE_REQUEST_INVALID);
    power.power = false;
    assert(gree_decide(&live, &power) == GREE_REQUEST_SEND);
    live.antifrost = false;
    assert(gree_decide(&live, &set_heat) == GREE_REQUEST_SEND);
    live.powered = false;
    assert(gree_decide(&live, &set_heat) == GREE_REQUEST_INVALID);
    power.power = true;
    assert(gree_decide(&live, &power) == GREE_REQUEST_SEND);
    live.mode = GREE_MODE_UNKNOWN;
    assert(gree_decide(&live, &power) == GREE_REQUEST_INVALID);

    assert(!gree_board_init());
    GreeBoardReading reading = {0};
    GreeStockUpdate update = {0};
    assert(!gree_board_read(&reading));
    assert(!gree_board_write(&update, reading.revision));
    return 0;
}

#ifndef GREE_FREESTANDING_TEST
int main(void)
{
    const int result = test_climate();
    if (result == 0) puts("Ajuste de temperatura, modos, antihielo y puerto inerte verificados.");
    return result;
}
#endif

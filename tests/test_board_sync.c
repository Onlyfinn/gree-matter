#include "gree_board_port.h"

#include <stddef.h>

#ifdef GREE_FREESTANDING_TEST
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
#else
#include <assert.h>
#endif

typedef struct {
    GreeBoardReading live;
    GreeBoardReading interleaved;
    GreeStockUpdate last_update;
    unsigned reads;
    unsigned write_attempts;
    unsigned applied;
    bool interleave;
    bool read_unavailable;
    bool reject_write;
    bool lose_ack;
    bool lose_readback;
} SimulatedBoard;

static SimulatedBoard board;

bool gree_board_read(GreeBoardReading *reading)
{
    ++board.reads;
    if (board.read_unavailable) {
        return false;
    }
    *reading = board.live;
    return true;
}

static void external_change(GreeSnapshot snapshot)
{
    board.live.snapshot = snapshot;
    ++board.live.revision;
}

bool gree_board_write(const GreeStockUpdate *update, uint32_t expected_revision)
{
    ++board.write_attempts;
    if (board.interleave) {
        board.interleave = false;
        board.live.stock_integer_celsius = board.interleaved.stock_integer_celsius;
        external_change(board.interleaved.snapshot);
    }
    if (expected_revision != board.live.revision || board.reject_write) {
        return false;
    }

    static const GreeMode modes[] = {
        GREE_MODE_AUTO, GREE_MODE_COOL, GREE_MODE_DRY, GREE_MODE_FAN, GREE_MODE_HEAT,
    };
    GreeSnapshot next = board.live.snapshot;
    for (uint8_t index = 0; index < update->count; ++index) {
        const GreeStockField field = update->fields[index];
        switch (field.property) {
        case GREE_STOCK_POW:
            next.powered = field.value != 0;
            break;
        case GREE_STOCK_MOD:
            next.mode = modes[field.value];
            break;
        case GREE_STOCK_SET_TEM:
            next.has_target = true;
            next.target_centi_c = (int16_t)(field.value * 100);
            break;
        }
    }
    board.last_update = *update;
    external_change(next);
    ++board.applied;
    board.read_unavailable = board.lose_readback;
    return !board.lose_ack;
}

static GreeMatterView start_cooling(void)
{
    board = (SimulatedBoard) {0};
    board.live.stock_integer_celsius = true;
    GreeSnapshot cooling = {
        .powered = true, .mode = GREE_MODE_COOL, .has_target = true, .target_centi_c = 2200,
        .has_room_temp = true, .room_centi_c = 2500,
    };
    external_change(cooling);
    return (GreeMatterView) {.cooling_target_centi_c = 2400, .heating_target_centi_c = 2100};
}

static const GreeRequest cooling_23 = {
    .operation = GREE_WRITE_COOLING_TARGET, .target_centi_c = 2300,
};

static int confirmed_changes(void)
{
    GreeMatterView view = start_cooling();
    gree_board_synchronize(&view, &cooling_23);
    assert(board.reads == 2 && board.write_attempts == 1 && board.applied == 1);
    assert(view.powered && view.mode == GREE_MODE_COOL && view.cooling_target_centi_c == 2300);
    assert(view.has_room_temp && view.room_centi_c == 2500 && view.heating_target_centi_c == 2100);
    assert(board.last_update.count == 1 && board.last_update.fields[0].property == GREE_STOCK_SET_TEM);
    assert(board.last_update.fields[0].value == 23);

    gree_board_synchronize(&view, &cooling_23);
    assert(board.reads == 3 && board.write_attempts == 1);

    GreeSnapshot remote = board.live.snapshot;
    remote.powered = false;
    external_change(remote);
    gree_board_synchronize(&view, NULL);
    assert(!view.powered && view.mode == GREE_MODE_UNKNOWN && view.cooling_target_centi_c == 2300);
    assert(board.write_attempts == 1);
    return 0;
}

static int interleaved_changes(void)
{
    GreeMatterView view = start_cooling();
    board.interleaved = board.live;
    board.interleaved.snapshot.mode = GREE_MODE_HEAT;
    board.interleaved.snapshot.target_centi_c = 2000;
    board.interleave = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.reads == 2 && board.write_attempts == 1 && board.applied == 0);
    assert(view.mode == GREE_MODE_HEAT && view.heating_target_centi_c == 2000);
    assert(view.cooling_target_centi_c == 2200);

    view = start_cooling();
    board.interleaved = board.live;
    board.interleaved.snapshot.target_centi_c = 2600;
    board.interleave = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.write_attempts == 1 && board.applied == 0 && view.cooling_target_centi_c == 2600);

    view = start_cooling();
    board.interleaved = board.live;
    board.interleaved.stock_integer_celsius = false;
    board.interleave = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(!board.live.stock_integer_celsius && board.write_attempts == 1 && board.applied == 0);
    assert(view.cooling_target_centi_c == 2200);

    const GreeRequest cooling_10 = {
        .operation = GREE_WRITE_COOLING_TARGET, .target_centi_c = 1000,
    };
    gree_board_synchronize(&view, &cooling_10);
    assert(board.write_attempts == 1 && view.cooling_target_centi_c == 2200);
    return 0;
}

static int recovery_from_failures(void)
{
    GreeMatterView view = start_cooling();
    gree_board_synchronize(&view, NULL);
    board.read_unavailable = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.write_attempts == 0 && !view.has_room_temp && view.cooling_target_centi_c == 2200);

    board.read_unavailable = false;
    board.reject_write = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.write_attempts == 1 && board.applied == 0 && view.cooling_target_centi_c == 2200);

    board.reject_write = false;
    board.lose_ack = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.write_attempts == 2 && board.applied == 1 && view.cooling_target_centi_c == 2300);

    view = start_cooling();
    board.lose_readback = true;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.applied == 1 && !view.has_room_temp && view.cooling_target_centi_c == 2200);
    board.read_unavailable = false;
    gree_board_synchronize(&view, NULL);
    assert(board.write_attempts == 1 && view.has_room_temp && view.cooling_target_centi_c == 2300);
    return 0;
}

static int stock_encoding(void)
{
    GreeMatterView view = start_cooling();
    const GreeRequest heating = {.operation = GREE_WRITE_MODE, .mode = GREE_MODE_HEAT};
    gree_board_synchronize(&view, &heating);
    assert(view.mode == GREE_MODE_HEAT && board.applied == 1 && board.last_update.count == 1);
    assert(board.last_update.fields[0].property == GREE_STOCK_MOD);
    assert(board.last_update.fields[0].value == 4);

    view = start_cooling();
    GreeSnapshot remote = board.live.snapshot;
    remote.powered = false;
    external_change(remote);
    gree_board_synchronize(&view, &heating);
    assert(view.powered && view.mode == GREE_MODE_HEAT && board.applied == 1);
    assert(board.last_update.count == 2 && board.last_update.fields[0].property == GREE_STOCK_POW);
    assert(board.last_update.fields[1].property == GREE_STOCK_MOD);

    view = start_cooling();
    board.live.stock_integer_celsius = false;
    gree_board_synchronize(&view, &cooling_23);
    assert(board.write_attempts == 0 && view.cooling_target_centi_c == 2200);
    gree_board_synchronize(&view, &heating);
    assert(view.mode == GREE_MODE_HEAT && board.last_update.count == 1);
    return 0;
}

int test_board_sync(void)
{
    int result = confirmed_changes();
    if (result != 0) return result;
    result = interleaved_changes();
    if (result != 0) return result;
    result = recovery_from_failures();
    if (result != 0) return result;
    return stock_encoding();
}

#ifndef GREE_FREESTANDING_TEST
int main(void)
{
    return test_board_sync();
}
#endif

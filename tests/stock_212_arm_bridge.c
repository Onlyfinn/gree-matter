/* Lab-only bridge for Unicorn. The host supplies a synthetic context and virtual wire. */
#include "gree_lan_212.h"

#include "gree_lan_212_lwip.h"

enum { LAN_SOCKET = LWIP_SOCKET_OFFSET + 1, EWPE_SOCKET = LWIP_SOCKET_OFFSET };

typedef struct {
    uint32_t transport;
    uint8_t *packet;
    uint8_t peer[20];
    uint32_t reply_length;
} StockRecord;

_Static_assert(offsetof(StockRecord, packet) == 4, "Stock packet offset");
_Static_assert(offsetof(StockRecord, peer) == 8, "Stock peer offset");
_Static_assert(offsetof(StockRecord, reply_length) == 28, "Stock reply length offset");

typedef int (*StockHandler)(void *context, StockRecord *message);

typedef struct {
    uint32_t client;
    uint32_t peer_port;
    uint32_t input_length;
    uint32_t output_length;
    uint32_t destination;
    uint32_t destination_port;
    uint8_t input[GREE_LAN_212_MAX_DATAGRAM];
    uint8_t output[GREE_LAN_212_MAX_DATAGRAM];
} Wire;

typedef struct {
    void *stock_context;
    StockHandler stock_handler;
    Wire *wire;
} Lab;

static int open_udp(void *context)
{
    (void)context;
    return LAN_SOCKET;
}

static bool bind_udp(void *context, int socket, uint32_t ip, uint16_t port)
{
    (void)context;
    return socket == LAN_SOCKET && ip == 0xC0000202u && port == GREE_LAN_212_PORT;
}

static void close_udp(void *context, int socket)
{
    (void)context;
    (void)socket;
}

static GreeLan212UdpResult receive_udp(void *context, int socket, uint8_t *request,
                                      size_t capacity, size_t *length, uint32_t *peer, uint16_t *port)
{
    Lab *lab = context;
    const Wire *wire = lab->wire;
    if (socket != LAN_SOCKET || wire->peer_port > UINT16_MAX) {
        return GREE_LAN_212_UDP_FAILED;
    }
    if (wire->input_length > capacity) {
        return GREE_LAN_212_UDP_DROPPED;
    }
    for (size_t i = 0; i < wire->input_length; ++i) {
        request[i] = wire->input[i];
    }
    *length = wire->input_length;
    *peer = wire->client;
    *port = (uint16_t)wire->peer_port;
    return GREE_LAN_212_UDP_DATAGRAM;
}

static bool send_udp(void *context, int socket, uint32_t peer, uint16_t port,
                     const uint8_t *reply, size_t length)
{
    Lab *lab = context;
    Wire *wire = lab->wire;
    if (socket != LAN_SOCKET || length > sizeof(wire->output)) {
        return false;
    }
    wire->output_length = length;
    wire->destination = peer;
    wire->destination_port = port;
    for (size_t i = 0; i < length; ++i) {
        wire->output[i] = reply[i];
    }
    return true;
}

static bool handle_stock_packet(void *context, uint32_t peer, uint16_t port, const uint8_t *request,
                                size_t length, uint8_t *reply, size_t capacity, size_t *written)
{
    Lab *lab = context;
    uint8_t packet[GREE_LAN_212_MAX_DATAGRAM + 1];
    StockRecord record = {
        .transport = 1,
        .packet = packet,
        .peer = {16, 2, (uint8_t)(port >> 8), (uint8_t)port,
                 (uint8_t)(peer >> 24), (uint8_t)(peer >> 16), (uint8_t)(peer >> 8), (uint8_t)peer},
    };
    for (size_t i = 0; i < length; ++i) {
        packet[i] = request[i];
    }
    packet[length] = 0;

    const int result = lab->stock_handler(lab->stock_context, &record);
    if (result <= 0 || (uint32_t)result != record.reply_length || record.reply_length > capacity) {
        return false;
    }
    for (size_t i = 0; i < record.reply_length; ++i) {
        reply[i] = packet[i];
    }
    *written = record.reply_length;
    return true;
}

int exercise_stock_212(void *stock_context, StockHandler stock_handler, Wire *wire)
{
    Lab lab = {stock_context, stock_handler, wire};
    const GreeLan212Port transport = {
        .context = &lab, .open_udp = open_udp, .bind_udp = bind_udp, .close_udp = close_udp,
        .send_udp = send_udp, .handle_stock_packet = handle_stock_packet, .receive_udp = receive_udp,
    };
    GreeLan212 service;
    if (!gree_lan_212_init(&service, &transport) || !gree_lan_212_start(&service, 0xC0000202u, 0xFFFFFF00u, true)) {
        return -1;
    }

    fd_set readers = {0};
    FD_SET(EWPE_SOCKET, &readers);
    int nfds = EWPE_SOCKET + 1;
    const GreeLan212Watch watch = gree_lan_212_lwip_watch(&service, &readers, &nfds);
    if (nfds != LAN_SOCKET + 1 || !FD_ISSET(EWPE_SOCKET, &readers) ||
        !gree_lan_212_lwip_readable(&service, watch, &readers, 2)) {
        return -2;
    }

    uint8_t request[GREE_LAN_212_MAX_DATAGRAM], reply[GREE_LAN_212_MAX_DATAGRAM];
    const GreeLan212PollResult result = gree_lan_212_poll(&service, request, sizeof(request), reply, sizeof(reply));
    gree_lan_212_stop(&service);
    return result;
}

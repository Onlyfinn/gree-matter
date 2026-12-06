#include "gree_lan_212.h"

#ifdef GREE_FREESTANDING_TEST
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
#else
#include <assert.h>
#endif

#define DEVICE_IP 0xC0A80002u
#define PEER_IP 0xC0A80003u
#define MASK 0xFFFFFF00u

typedef struct {
    unsigned opens;
    unsigned closes;
    unsigned accepted;
    unsigned replies;
    unsigned reads;
    uint32_t bound_ip;
    uint16_t bound_port;
    bool reject_bind;
    bool reject_packet;
    bool fail_send;
    GreeLan212UdpResult received;
    size_t reported_length;
    uint32_t peer;
} Lab;

static int open_udp(void *context)
{
    Lab *lab = context;
    return (int)++lab->opens;
}

static bool bind_udp(void *context, int socket, uint32_t ip, uint16_t port)
{
    (void)socket;
    Lab *lab = context;
    lab->bound_ip = ip;
    lab->bound_port = port;
    return !lab->reject_bind;
}

static void close_udp(void *context, int socket)
{
    (void)socket;
    Lab *lab = context;
    ++lab->closes;
}

static bool send_udp(void *context, int socket, uint32_t ip, uint16_t port,
                     const uint8_t *data, size_t length)
{
    (void)socket;
    Lab *lab = context;
    ++lab->replies;
    return !lab->fail_send && ip == PEER_IP && port == 8123 && length == 1 && data[0] == 42;
}

static bool handle_stock_packet(void *context, uint32_t peer, uint16_t port,
                                const uint8_t *request, size_t length,
                                uint8_t *reply, size_t capacity, size_t *written)
{
    Lab *lab = context;
    ++lab->accepted;
    if (lab->reject_packet || peer != PEER_IP || port != 8123 || length != 1 ||
        request[0] != 7 || capacity == 0) {
        return false;
    }
    reply[0] = 42;
    *written = 1;
    return true;
}

static GreeLan212UdpResult receive_udp(void *context, int socket, uint8_t *request,
                                      size_t capacity, size_t *length, uint32_t *peer, uint16_t *port)
{
    (void)socket;
    Lab *lab = context;
    ++lab->reads;
    if (lab->received == GREE_LAN_212_UDP_DATAGRAM && capacity >= 1) {
        request[0] = 7;
        *length = lab->reported_length;
        *peer = lab->peer;
        *port = 8123;
    }
    return lab->received;
}

int test_lan_212(void)
{
    Lab lab = {0};
    GreeLan212 service;
    GreeLan212Port port = {
        .context = &lab,
        .open_udp = open_udp,
        .bind_udp = bind_udp,
        .close_udp = close_udp,
        .send_udp = send_udp,
        .handle_stock_packet = handle_stock_packet,
        .receive_udp = receive_udp,
    };
    assert(!gree_lan_212_init(&service, NULL));
    assert(!gree_lan_212_start(&service, DEVICE_IP, MASK, true));

    assert(gree_lan_212_init(&service, &port));
    assert(!gree_lan_212_start(&service, DEVICE_IP, MASK, false));
    assert(!gree_lan_212_start(&service, DEVICE_IP, 0, true));
    assert(lab.opens == 0);

    lab.reject_bind = true;
    assert(!gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    lab.reject_bind = false;
    assert(lab.opens == 1 && lab.closes == 1 && service.socket == -1);
    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    assert(lab.opens == 2 && lab.bound_ip == DEVICE_IP && lab.bound_port == 7000);

    const uint8_t request = 7;
    uint8_t reply;
    assert(!gree_lan_212_receive(&service, 0xC0A80101u, 8123, &request, 1, &reply, 1));
    assert(!gree_lan_212_receive(&service, 0xC0A800FFu, 8123, &request, 1, &reply, 1));
    assert(lab.accepted == 0 && lab.replies == 0);

    lab.reject_packet = true;
    assert(!gree_lan_212_receive(&service, PEER_IP, 8123, &request, 1, &reply, 1));
    assert(lab.accepted == 1 && lab.replies == 0);
    lab.reject_packet = false;
    assert(gree_lan_212_receive(&service, PEER_IP, 8123, &request, 1, &reply, 1));
    assert(lab.accepted == 2 && lab.replies == 1);
    lab.fail_send = true;
    assert(!gree_lan_212_receive(&service, PEER_IP, 8123, &request, 1, &reply, 1));
    assert(lab.replies == 2);

    assert(gree_lan_212_start(&service, DEVICE_IP + 2, MASK, true));
    assert(lab.closes == 2 && lab.opens == 3 && lab.bound_ip == DEVICE_IP + 2);
    assert(!gree_lan_212_start(&service, DEVICE_IP + 2, MASK, false));
    assert(!gree_lan_212_receive(&service, PEER_IP, 8123, &request, 1, &reply, 1));
    gree_lan_212_stop(&service);
    assert(lab.closes == 3 && lab.replies == 2);

    uint8_t input;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_STOPPED);
    assert(lab.reads == 0);
    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    lab.fail_send = false;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_IDLE);
    assert(lab.reads == 1);
    lab.received = GREE_LAN_212_UDP_DROPPED;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_DROPPED);
    lab.received = GREE_LAN_212_UDP_DATAGRAM;
    lab.peer = PEER_IP;
    lab.reported_length = 2;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_DROPPED);
    assert(lab.reads == 3 && lab.accepted == 3 && lab.replies == 2);

    lab.reported_length = 1;
    lab.reject_packet = true;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_DROPPED);
    assert(lab.reads == 4 && lab.replies == 2);
    lab.reject_packet = false;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_HANDLED);
    assert(lab.reads == 5 && lab.replies == 3 && reply == 42);

    lab.received = GREE_LAN_212_UDP_FAILED;
    assert(gree_lan_212_poll(&service, &input, 1, &reply, 1) == GREE_LAN_212_POLL_STOPPED);
    assert(lab.reads == 6 && lab.closes == 4 && service.socket == -1);
    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    gree_lan_212_stop(&service);
    return 0;
}

#ifndef GREE_FREESTANDING_TEST
int main(void)
{
    return test_lan_212();
}
#endif

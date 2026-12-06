#include "gree_lan_212_lwip.h"

#ifdef GREE_FREESTANDING_TEST
#define assert(condition) do { if (!(condition)) return __LINE__; } while (0)
#else
#include <assert.h>
#endif

#define DEVICE_IP 0xC0000202u
#define PEER_IP 0xC0000203u
#define MASK 0xFFFFFF00u

enum { CLOUD_FD = LWIP_SOCKET_OFFSET, LOCAL_FD = LWIP_SOCKET_OFFSET + 1 };

typedef struct {
    unsigned reads;
    unsigned closes;
    unsigned replies;
} Lab;

static int open_udp(void *context)
{
    (void)context;
    return LOCAL_FD;
}

static bool bind_udp(void *context, int fd, uint32_t ip, uint16_t port)
{
    (void)context;
    return fd == LOCAL_FD && ip == DEVICE_IP && port == GREE_LAN_212_PORT;
}

static void close_udp(void *context, int fd)
{
    Lab *lab = context;
    if (fd == LOCAL_FD) {
        ++lab->closes;
    }
}

static bool send_udp(void *context, int fd, uint32_t peer, uint16_t port,
                     const uint8_t *reply, size_t length)
{
    Lab *lab = context;
    if (fd != LOCAL_FD || peer != PEER_IP || port != 40000 || length != 1 || reply[0] != 20) {
        return false;
    }
    ++lab->replies;
    return true;
}

static GreeLan212UdpResult receive_udp(void *context, int fd, uint8_t *request,
                                      size_t capacity, size_t *length, uint32_t *peer, uint16_t *port)
{
    Lab *lab = context;
    if (fd != LOCAL_FD || capacity == 0) {
        return GREE_LAN_212_UDP_FAILED;
    }
    ++lab->reads;
    *request = 10;
    *length = 1;
    *peer = PEER_IP;
    *port = 40000;
    return GREE_LAN_212_UDP_DATAGRAM;
}

static bool handle(void *context, uint32_t peer, uint16_t port, const uint8_t *request, size_t length,
                   uint8_t *reply, size_t capacity, size_t *written)
{
    (void)context;
    if (peer != PEER_IP || port != 40000 || length != 1 || request[0] != 10 || capacity == 0) {
        return false;
    }
    *reply = 20;
    *written = 1;
    return true;
}

int test_lan_select(void)
{
    Lab lab = {0};
    GreeLan212 service;
    const GreeLan212Port port = {
        .context = &lab, .open_udp = open_udp, .bind_udp = bind_udp, .close_udp = close_udp,
        .send_udp = send_udp, .handle_stock_packet = handle, .receive_udp = receive_udp,
    };
    assert(gree_lan_212_init(&service, &port));

    fd_set readfds = {0};
    FD_SET(CLOUD_FD, &readfds);
    int nfds = CLOUD_FD + 1;
    GreeLan212Watch watch = gree_lan_212_lwip_watch(&service, &readfds, &nfds);
    assert(watch.socket == -1 && nfds == CLOUD_FD + 1 && FD_ISSET(CLOUD_FD, &readfds));

    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    watch = gree_lan_212_lwip_watch(&service, &readfds, &nfds);
    assert(watch.socket == LOCAL_FD && nfds == LOCAL_FD + 1);
    assert(FD_ISSET(CLOUD_FD, &readfds) && FD_ISSET(LOCAL_FD, &readfds));
    assert(!gree_lan_212_lwip_readable(&service, watch, &readfds, -1));
    assert(!gree_lan_212_lwip_readable(&service, watch, &readfds, 0));
    FD_CLR(LOCAL_FD, &readfds);
    assert(!gree_lan_212_lwip_readable(&service, watch, &readfds, 1));
    assert(FD_ISSET(CLOUD_FD, &readfds) && lab.reads == 0);

    FD_SET(LOCAL_FD, &readfds);
    assert(gree_lan_212_lwip_readable(&service, watch, &readfds, 2));
    uint8_t request, reply;
    assert(gree_lan_212_poll(&service, &request, 1, &reply, 1) == GREE_LAN_212_POLL_HANDLED);
    assert(lab.reads == 1 && lab.replies == 1 && FD_ISSET(CLOUD_FD, &readfds));

    gree_lan_212_stop(&service);
    assert(gree_lan_212_start(&service, DEVICE_IP, MASK, true));
    assert(service.socket == watch.socket && lab.closes == 1);
    assert(!gree_lan_212_lwip_readable(&service, watch, &readfds, 2));
    watch = gree_lan_212_lwip_watch(&service, &readfds, &nfds);
    assert(gree_lan_212_lwip_readable(&service, watch, &readfds, 2));
    gree_lan_212_stop(&service);
    assert(lab.closes == 2 && FD_ISSET(CLOUD_FD, &readfds));
    return 0;
}

#ifndef GREE_FREESTANDING_TEST
int main(void)
{
    return test_lan_select();
}
#endif

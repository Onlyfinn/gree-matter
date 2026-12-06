#include "gree_lan_212_lwip.h"

#include "lwip/def.h"
#include "lwip/errno.h"
#include "lwip/sockets.h"

#ifndef LWIP_PROVIDE_ERRNO
#include <errno.h>
#endif

static int open_udp(void *context)
{
    (void)context;
    const int fd = lwip_socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (fd < 0) {
        return fd;
    }

    unsigned long nonblocking = 1;
    if (lwip_ioctl(fd, FIONBIO, &nonblocking) != 0) {
        lwip_close(fd);
        return -1;
    }
#if IP_SOF_BROADCAST_RECV
    const int broadcast = 1;
    if (lwip_setsockopt(fd, SOL_SOCKET, SO_BROADCAST, &broadcast, sizeof(broadcast)) != 0) {
        lwip_close(fd);
        return -1;
    }
#endif
    return fd;
}

static struct sockaddr_in address(uint32_t ip, uint16_t port)
{
    return (struct sockaddr_in) {
        .sin_len = sizeof(struct sockaddr_in),
        .sin_family = AF_INET,
        .sin_port = lwip_htons(port),
        .sin_addr = { .s_addr = lwip_htonl(ip) },
    };
}

static bool bind_udp(void *context, int fd, uint32_t ip, uint16_t port)
{
    (void)context;
    const struct sockaddr_in local = address(ip, port);
    return lwip_bind(fd, (const struct sockaddr *)&local, sizeof(local)) == 0;
}

static void close_udp(void *context, int fd)
{
    (void)context;
    lwip_close(fd);
}

static GreeLan212UdpResult receive_udp(void *context, int fd, uint8_t *request,
                                      size_t capacity, size_t *length, uint32_t *peer_ip,
                                      uint16_t *peer_port)
{
    (void)context;
    struct sockaddr_in peer = {0};
    struct iovec buffer = {.iov_base = request, .iov_len = capacity};
    struct msghdr datagram = {
        .msg_name = &peer,
        .msg_namelen = sizeof(peer),
        .msg_iov = &buffer,
        .msg_iovlen = 1,
    };
    const ssize_t received = lwip_recvmsg(fd, &datagram, MSG_DONTWAIT);
    if (received < 0) {
        return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR ?
            GREE_LAN_212_UDP_EMPTY : GREE_LAN_212_UDP_FAILED;
    }
    if (received == 0 || (size_t)received > capacity || (datagram.msg_flags & MSG_TRUNC) ||
        datagram.msg_namelen != sizeof(peer) || peer.sin_family != AF_INET) {
        return GREE_LAN_212_UDP_DROPPED;
    }

    *length = (size_t)received;
    *peer_ip = lwip_ntohl(peer.sin_addr.s_addr);
    *peer_port = lwip_ntohs(peer.sin_port);
    return GREE_LAN_212_UDP_DATAGRAM;
}

static bool send_udp(void *context, int fd, uint32_t ip, uint16_t port,
                     const uint8_t *reply, size_t length)
{
    (void)context;
    const struct sockaddr_in peer = address(ip, port);
    return lwip_sendto(fd, reply, length, 0, (const struct sockaddr *)&peer, sizeof(peer)) ==
        (ssize_t)length;
}

void gree_lan_212_use_lwip(GreeLan212Port *port)
{
    port->open_udp = open_udp;
    port->bind_udp = bind_udp;
    port->close_udp = close_udp;
    port->receive_udp = receive_udp;
    port->send_udp = send_udp;
}

#if LWIP_SOCKET_SELECT
GreeLan212Watch gree_lan_212_lwip_watch(const GreeLan212 *service, fd_set *readfds, int *nfds)
{
    const int fd = service->socket;
    if (fd < LWIP_SOCKET_OFFSET || fd >= LWIP_SELECT_MAXNFDS) {
        return (GreeLan212Watch) {.socket = -1};
    }

    FD_SET(fd, readfds);
    if (fd >= *nfds) {
        *nfds = fd + 1;
    }
    return (GreeLan212Watch) {.socket = fd, .epoch = service->socket_epoch};
}

bool gree_lan_212_lwip_readable(const GreeLan212 *service, GreeLan212Watch watch,
                                const fd_set *readfds, int select_result)
{
    return select_result > 0 && watch.socket >= 0 && watch.socket == service->socket &&
        watch.epoch == service->socket_epoch && FD_ISSET(watch.socket, readfds);
}
#endif

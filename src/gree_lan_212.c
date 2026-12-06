#include "gree_lan_212.h"

bool gree_lan_212_init(GreeLan212 *service, const GreeLan212Port *port)
{
    *service = (GreeLan212) {.socket = -1};
    if (!port || !port->open_udp || !port->bind_udp || !port->close_udp ||
        !port->send_udp || !port->handle_stock_packet) {
        return false;
    }

    service->port = port;
    return true;
}

void gree_lan_212_stop(GreeLan212 *service)
{
    if (service->socket >= 0) {
        const int socket = service->socket;
        service->socket = -1;
        ++service->socket_epoch;
        service->port->close_udp(service->port->context, socket);
    }
}

bool gree_lan_212_start(GreeLan212 *service, uint32_t ip, uint32_t mask,
                        bool authenticated_port_ready)
{
    const GreeLan212Port *port = service->port;
    const uint32_t host_mask = ~mask;
    if (!port || !authenticated_port_ready || ip == 0 || mask == 0 ||
        (host_mask & (host_mask + 1)) != 0 || (ip & host_mask) == 0 ||
        (ip & host_mask) == host_mask || (ip >> 28) >= 14) {
        gree_lan_212_stop(service);
        return false;
    }
    if (service->socket >= 0 && service->ip == ip && service->mask == mask) {
        return true;
    }

    gree_lan_212_stop(service);
    const int socket = port->open_udp(port->context);
    if (socket < 0) {
        return false;
    }
    if (!port->bind_udp(port->context, socket, ip, GREE_LAN_212_PORT)) {
        port->close_udp(port->context, socket);
        return false;
    }
    service->ip = ip;
    service->mask = mask;
    service->socket = socket;
    return true;
}

bool gree_lan_212_receive(GreeLan212 *service, uint32_t peer, uint16_t port,
                          const uint8_t *data, size_t length, uint8_t *reply, size_t capacity)
{
    if (service->socket < 0 || port == 0 || !data || length == 0 ||
        length > GREE_LAN_212_MAX_DATAGRAM || !reply || capacity == 0) {
        return false;
    }
    const uint32_t host = peer & ~service->mask;
    if ((peer & service->mask) != (service->ip & service->mask) ||
        peer == service->ip || host == 0 || host == ~service->mask) {
        return false;
    }

    size_t written = 0;
    const GreeLan212Port *adapter = service->port;
    if (!adapter->handle_stock_packet(adapter->context, peer, port, data, length, reply, capacity, &written) ||
        written > capacity || written > GREE_LAN_212_MAX_DATAGRAM) {
        return false;
    }
    return written == 0 ||
        adapter->send_udp(adapter->context, service->socket, peer, port, reply, written);
}

GreeLan212PollResult gree_lan_212_poll(GreeLan212 *service, uint8_t *request, size_t request_capacity,
                                     uint8_t *reply, size_t reply_capacity)
{
    const GreeLan212Port *adapter = service->port;
    if (service->socket < 0 || !adapter->receive_udp ||
        !request || request_capacity == 0 || !reply || reply_capacity == 0) {
        return GREE_LAN_212_POLL_STOPPED;
    }

    if (request_capacity > GREE_LAN_212_MAX_DATAGRAM) {
        request_capacity = GREE_LAN_212_MAX_DATAGRAM;
    }
    size_t length = 0;
    uint32_t peer = 0;
    uint16_t peer_port = 0;
    const GreeLan212UdpResult result = adapter->receive_udp(adapter->context, service->socket,
                                                           request, request_capacity, &length,
                                                           &peer, &peer_port);
    switch (result) {
    case GREE_LAN_212_UDP_EMPTY:
        return GREE_LAN_212_POLL_IDLE;
    case GREE_LAN_212_UDP_DATAGRAM:
        if (length <= request_capacity &&
            gree_lan_212_receive(service, peer, peer_port, request, length, reply, reply_capacity)) {
            return GREE_LAN_212_POLL_HANDLED;
        }
        return GREE_LAN_212_POLL_DROPPED;
    case GREE_LAN_212_UDP_DROPPED:
        return GREE_LAN_212_POLL_DROPPED;
    case GREE_LAN_212_UDP_FAILED:
        break;
    }
    gree_lan_212_stop(service);
    return GREE_LAN_212_POLL_STOPPED;
}

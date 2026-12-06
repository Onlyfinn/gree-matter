#ifndef GREE_LAN_212_H
#define GREE_LAN_212_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define GREE_LAN_212_PORT 7000
#define GREE_LAN_212_MAX_DATAGRAM 1472

/* IPv4 values use host order. This port belongs to the local service only. */
typedef struct {
    void *context;
    int (*open_udp)(void *context);
    bool (*bind_udp)(void *context, int socket, uint32_t ip, uint16_t port);
    void (*close_udp)(void *context, int socket);
    bool (*send_udp)(void *context, int socket, uint32_t ip, uint16_t port,
                     const uint8_t *reply, size_t length);
    /*
     * The stock protocol adapter authenticates, applies pairing policy and
     * handles the request. Return false for a rejected or invalid packet.
     * A successful call can set reply length to zero for a one-way request.
     */
    bool (*handle_stock_packet)(void *context, uint32_t peer, uint16_t port,
                                const uint8_t *request, size_t length,
                                uint8_t *reply, size_t capacity, size_t *written);
} GreeLan212Port;

typedef struct {
    const GreeLan212Port *port;
    uint32_t ip;
    uint32_t mask;
    int socket;
} GreeLan212;

/* Use one task and pass only complete datagrams to the service. */
bool gree_lan_212_init(GreeLan212 *service, const GreeLan212Port *port);
bool gree_lan_212_start(GreeLan212 *service, uint32_t ip, uint32_t mask,
                        bool authenticated_port_ready);
void gree_lan_212_stop(GreeLan212 *service);
bool gree_lan_212_receive(GreeLan212 *service, uint32_t peer, uint16_t port,
                          const uint8_t *data, size_t length, uint8_t *reply, size_t capacity);

#endif

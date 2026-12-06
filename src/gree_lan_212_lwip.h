#ifndef GREE_LAN_212_LWIP_H
#define GREE_LAN_212_LWIP_H

#include "gree_lan_212.h"
#include "lwip/sockets.h"

/* Fill only the socket callbacks. Supply the verified stock handler separately. */
void gree_lan_212_use_lwip(GreeLan212Port *port);

#if LWIP_SOCKET_SELECT
typedef struct {
    int socket;
    uint32_t epoch;
} GreeLan212Watch;

/* Preserve the cloud descriptors already present in the caller's read set. */
GreeLan212Watch gree_lan_212_lwip_watch(const GreeLan212 *service, fd_set *readfds, int *nfds);
bool gree_lan_212_lwip_readable(const GreeLan212 *service, GreeLan212Watch watch,
                                const fd_set *readfds, int select_result);
#endif

#endif

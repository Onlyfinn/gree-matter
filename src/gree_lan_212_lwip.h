#ifndef GREE_LAN_212_LWIP_H
#define GREE_LAN_212_LWIP_H

#include "gree_lan_212.h"

/* Fill only the socket callbacks. Supply the verified stock handler separately. */
void gree_lan_212_use_lwip(GreeLan212Port *port);

#endif

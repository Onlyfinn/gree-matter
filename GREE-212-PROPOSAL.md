# Gree 4MWB65VR firmware 2.12 LAN compatibility proposal

This package is for the Gree Wi-Fi firmware engineering team. It proposes restoring local control on the current 2.12 codebase while retaining GREE+ and Ewpe Smart, and considering the fix for an official 2.13 update. It contains reference source and offline tests. The device firmware and hardware release checks remain with Gree.

## Affected build

- Module family and firmware code are `U-4MWB65VR` and `362001068254`.
- Working comparison build is `362001068254+U-4MWB65VRV2.11.bin`.
- Affected European build is `362001068254+U-4MWB65VRV2.12.bin`. The reference OTA file is 1,056,800 bytes with SHA-256 `7bf6e98b043a81a5901b99cd351f2a6472d176189640e7ac39934c09434bb96d`. [Gree firmware catalog](http://eu.grih.gree.com/wifiModule/Lastversion?firmwareCode=362001068254)

To reproduce on a bench unit, connect a local controller and the module to the same IPv4 subnet. In 2.11, verify discovery on UDP/7000 and an authenticated state read. Repeat with the official 2.12 on an equivalent test unit. Record cloud app operation separately. Run the signed release procedure and recovery checks on a bench module before any field rollout. [Independent report for the same module](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

## What changed in 2.12

Offsets below are file offsets for the exact 2.12 reference above. The original factory instructions were executed for the tests.

| Stage | 2.11 behavior | 2.12 evidence |
|---|---|---|
| Start the local socket | Opens and binds an IPv4 UDP socket at port 7000. | The task at `0x02FA90` prepares the endpoint. Its local descriptor remains `-1` on the tested startup routes. |
| Wait and receive | Adds the LAN descriptor to the read set and reads the datagram with its originating endpoint. | The wait at `0x02FB7E` can include the LAN descriptor in `nfds` while omitting its bit from the read set. Providing a valid descriptor in emulation still left it unselected. |
| Return the reply | Sends the reply to the datagram source. | The packet processor at `0x02EAB0` still generates the packet. Its reply path reaches `0x02DB48`. With a LAN record this routine returns an error. The EWPE transport still invokes the TLS writer. |

The three changes together explain the loss of local control in the tested build. The original packet processor generated a discovery reply, authenticated a paired state request and returned an encrypted command acknowledgment. It rejected altered authenticated input before the command handler. The key, network identity and appliance state used in these tests were synthetic.

## Source integration

Use the existing communications task as the sole owner of the LAN socket and the production packet context. Open UDP/7000 after the station obtains its IPv4 address and the existing LAN policy is ready. Close it on lease loss, interface change or withdrawal of LAN authorization. Call the start function again on the next appropriate link event. The reference filters same-subnet IPv4 sources.

Add the LAN descriptor to the same `select()` read set as EWPE. Preserve the existing cloud descriptors and update `nfds` for whichever descriptor is largest. Process pending EWPE work and at most one LAN datagram per dispatch turn. The readiness check rejects an event from a closed socket even if lwIP has reused its numeric descriptor. Retain the task's existing wait and retry policy.

Integrate `handle_stock_packet` with the production **LAN-authorized** entry point. Carry the originating endpoint through dispatch. Preserve discovery and pairing rules, authentication and authorization for each operation, and the original response codec. Apply the same transport restrictions as the supported LAN implementation to cloud-only operations. Use a mutable buffer with room for a NUL terminator if the stock parser requires it. For the LAN response, return the serialized datagram to the adapter for `sendto()`. Keep the cloud response on the original TLS path.

This is the placement in the factory task. `factory_authorized_lan_handler`, the station state, and the existing cloud functions are integration points for Gree's source tree.

```c
GreeLan212Port port = {
    .context = factory_context,
    .handle_stock_packet = factory_authorized_lan_handler,
};
gree_lan_212_use_lwip(&port);
GreeLan212 lan;
if (!gree_lan_212_init(&lan, &port)) {
    return;
}

/* Run start/stop on station or LAN-policy changes in this same task. */
gree_lan_212_start(&lan, station_ipv4, station_netmask, lan_policy_ready);

/* In each iteration, after adding the existing factory descriptors. */
const GreeLan212Watch watch = gree_lan_212_lwip_watch(&lan, &readfds, &nfds);
const int ready = lwip_select(nfds, &readfds, NULL, NULL, &timeout);
service_existing_factory_events(ready, &readfds);
if (gree_lan_212_lwip_readable(&lan, watch, &readfds, ready)) {
    gree_lan_212_poll(&lan, lan_rx, sizeof(lan_rx), lan_tx, sizeof(lan_tx));
}
```

Keep the caller's buffers and adapter instance alive for the life of the task. Rebuild the descriptor set on each iteration. Integrate with the SDK's broadcast receive behavior so same-subnet discovery works, and retain the current firewall and product settings. Nothing in the reference initiates a cloud session or changes the OTA path.

## Reproduce the offline tests

Run from the root of the extracted package. Obtain both original OTA reference files from their published links. They are checked by SHA-256 and are supplied separately from this package.

```sh
python3 -m pip install unicorn==2.1.4 pycryptodome
python3 verify_local_control.py /path/to/stock-2.11.bin /path/to/stock-2.12.bin
python3 verify_ota_recovery.py /path/to/stock-2.11.bin /path/to/stock-2.12.bin
cc -std=c11 -Wall -Wextra -Werror -I src src/gree_lan_212.c tests/test_lan_212.c -o test_lan_212
./test_lan_212
cc -std=c11 -Wall -Wextra -Werror -fPIC -shared -I src src/gree_lan_212.c -o libgree_lan_212.so
PYTHONPATH=. python3 tests/test_lan_roundtrip.py /path/to/stock-2.12.bin ./libgree_lan_212.so
```

`tests/test_lan_select.c` exercises the wait-set integration in both default and nonzero lwIP descriptor-offset configurations. It uses the SDK headers and fake network I/O, and was executed as an ARM Cortex-M33 object linked for emulation. The tests contrast a cloud-only readiness notification with a simultaneous LAN notification and cover close/reopen descriptor reuse.

The package includes the compiled ARM bridge in `lab/`. To rebuild it, configure lwIP headers with `NO_SYS=0`, `LWIP_SOCKET=1`, `LWIP_SOCKET_SELECT=1`, IPv4 and UDP enabled. Compile `src/gree_lan_212.c`, `src/gree_lan_212_lwip.c` and `tests/stock_212_arm_bridge.c` with Cortex-M33 Thumb code, the Realtek lwIP headers and function/data sections. Link using LLVM lld for the lab address range, with `--image-base=0x30000000 -Ttext=0x30010000 --gc-sections -e exercise_stock_212`. The ELF is a test executable for Unicorn.

```sh
PYTHONPATH=. python3 tests/test_stock_212_arm_bridge.py /path/to/stock-2.12.bin ./lab/stock_212_arm_bridge.elf
```

The ARM adapter and the unmodified stock packet handler run in the same emulated CPU. This uses synthetic pairing state and models ROM calls, radio and socket I/O. It verifies the native calling convention, packet layout, reply extraction and return to the originating peer. The emulated command acknowledgment does not measure the effect on an indoor unit.

## Checks for an official 2.13 release

1. Verify local broadcast discovery, new pairing and migration of an existing pairing. Verify authenticated status and control in a supported local client while internet access is temporarily unavailable.
2. Verify GREE+ and Ewpe Smart, the physical remote and the indoor board while LAN and cloud requests arrive concurrently. Check state convergence and confirm that local traffic cannot access cloud-only operations.
3. Exercise DHCP renewals, network changes, rapid Wi-Fi reconnects and socket allocation failures. Verify that truncated or unauthorized datagrams yield no reply and do not block cloud work.
4. Validate the vendor build and signed OTA flow on the target hardware. In the 2.12 updater test, 8 of 28 interruption points left only the candidate marked. The documented AmebaD selection model did not fall back after full activation when the new application lost Wi-Fi. Test recovery independently of Wi-Fi on a bench module. [Realtek AN0400, §12.3](https://files.seeedstudio.com/products/102110419/Basic%20documents/AN0400%20Ameba-D%20Application%20Note_v3_watermark.pdf#page=99)

The proposal targets recovery of LAN behavior. Matter support is a separate development milestone.

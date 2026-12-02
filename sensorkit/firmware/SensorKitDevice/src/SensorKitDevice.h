// SensorKitDevice: the device side of the SensorKit test protocol.
//
// HTTP API (port 80):
//   GET  /info    {"device","app","firmware_hash","protocol"}
//   POST /run     ?mode=&a=&b=&c=   starts a run (409 if busy, 400 if rejected)
//   POST /stop    stops immediately (GET also accepted, for safety)
//   GET  /status  {"busy","state","run","run_ms"}
//   GET  /log     {"run","run_ms","busy","overflow","events":[{"t","e","v"}]}
//
// Serial (115200): "run <mode> <a> <b> <c>", "stop", "status".
#ifndef SENSORKIT_DEVICE_H
#define SENSORKIT_DEVICE_H

#include "sk_hal.h"

#define SENSORKIT_PROTOCOL 1

namespace SensorKit {
// If wifiSsid is empty, the board starts its own access point named deviceName
// (password "sensorkit"), reachable at http://192.168.4.1.
void begin(const char* deviceName, const char* appName, const char* firmwareHash,
           const char* wifiSsid, const char* wifiPassword);
// Call from loop(). Serves HTTP/serial and runs app_loop().
void handle();
}  // namespace SensorKit

#endif

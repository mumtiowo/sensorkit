// SensorKit virtual-rig harness.
//
// Compiles an application's unchanged app_logic.h for the host PC and runs it
// against a virtual millisecond clock. Every output change and firmware log
// event is printed as one JSON object per line; the Python rig turns the
// output timeline into physics (motors) or light states (LEDs).
//
// Usage:
//   firmware info
//   firmware boot
//   firmware run <mode> <a> <b> <c> [stop_at_ms] [max_ms]
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include "sk_hal.h"

static unsigned long g_now = 0;

void sk_output(uint8_t channel, int value) {
  std::printf("{\"type\":\"out\",\"t\":%lu,\"ch\":%u,\"v\":%d}\n", g_now, (unsigned)channel, value);
}

void sk_log(const char* event, long value) {
  std::printf("{\"type\":\"log\",\"t\":%lu,\"e\":\"%s\",\"v\":%ld}\n", g_now, event, value);
}

#include "app_logic.h"

#ifndef SK_FIRMWARE_HASH
#define SK_FIRMWARE_HASH "unknown"
#endif

static std::string g_lastState;

static void emitStateIfChanged() {
  std::string s = app_state();
  if (s != g_lastState) {
    g_lastState = s;
    std::printf("{\"type\":\"state\",\"t\":%lu,\"s\":\"%s\"}\n", g_now, s.c_str());
  }
}

int main(int argc, char** argv) {
  if (argc >= 2 && std::strcmp(argv[1], "info") == 0) {
    std::printf("{\"type\":\"info\",\"firmware_hash\":\"%s\"}\n", SK_FIRMWARE_HASH);
    return 0;
  }
  if (argc >= 2 && std::strcmp(argv[1], "boot") == 0) {
    g_now = 0;
    app_setup();
    emitStateIfChanged();
    return 0;
  }
  if (argc < 6 || std::strcmp(argv[1], "run") != 0) {
    std::fprintf(stderr, "usage: firmware info | boot | run <mode> <a> <b> <c> [stop_at_ms] [max_ms]\n");
    return 2;
  }
  int mode = std::atoi(argv[2]);
  long a = std::atol(argv[3]);
  long b = std::atol(argv[4]);
  long c = std::atol(argv[5]);
  long stopAt = argc > 6 ? std::atol(argv[6]) : -1;
  long maxMs = argc > 7 ? std::atol(argv[7]) : 120000;

  g_now = 0;
  app_setup();
  emitStateIfChanged();
  if (!app_run(mode, a, b, c, 0)) {
    std::printf("{\"type\":\"rejected\",\"t\":0}\n");
    return 0;
  }
  emitStateIfChanged();
  for (g_now = 1; (long)g_now <= maxMs; ++g_now) {
    if (stopAt >= 0 && (long)g_now == stopAt) {
      app_stop(g_now);
    } else {
      app_loop(g_now);
    }
    emitStateIfChanged();
    if (!app_busy()) break;
  }
  std::printf("{\"type\":\"end\",\"t\":%lu,\"busy\":%s}\n", g_now, app_busy() ? "true" : "false");
  return 0;
}

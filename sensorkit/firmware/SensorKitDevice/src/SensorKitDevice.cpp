#include "SensorKitDevice.h"

#if defined(ARDUINO)
#include <Arduino.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <WiFi.h>

namespace {

struct LogEvent {
  unsigned long t;
  char e[24];
  long v;
};

const int kMaxEvents = 96;
LogEvent g_events[kMaxEvents];
int g_count = 0;
bool g_overflow = false;
unsigned long g_runStart = 0;
unsigned long g_runCounter = 0;
const char* g_device = "sensorkit";
const char* g_app = "app";
const char* g_hash = "unknown";
WebServer g_server(80);
String g_serialLine;

String jsonEscape(const char* s) {
  String out;
  for (const char* p = s; *p; ++p) {
    if (*p == '"' || *p == '\\') out += '\\';
    out += *p;
  }
  return out;
}

void sendJson(int code, const String& body) {
  g_server.sendHeader("Cache-Control", "no-store");
  g_server.send(code, "application/json", body);
}

long argLong(const char* name, long fallback) {
  if (!g_server.hasArg(name)) return fallback;
  return g_server.arg(name).toInt();
}

unsigned long runMs() { return g_runCounter ? millis() - g_runStart : 0; }

String statusJson() {
  String s = "{\"busy\":";
  s += app_busy() ? "true" : "false";
  s += ",\"state\":\"";
  s += jsonEscape(app_state());
  s += "\",\"run\":";
  s += g_runCounter;
  s += ",\"run_ms\":";
  s += runMs();
  s += "}";
  return s;
}

String logJson() {
  String s = "{\"run\":";
  s += g_runCounter;
  s += ",\"run_ms\":";
  s += runMs();
  s += ",\"busy\":";
  s += app_busy() ? "true" : "false";
  s += ",\"overflow\":";
  s += g_overflow ? "true" : "false";
  s += ",\"events\":[";
  for (int i = 0; i < g_count; ++i) {
    if (i) s += ",";
    s += "{\"t\":";
    s += g_events[i].t;
    s += ",\"e\":\"";
    s += jsonEscape(g_events[i].e);
    s += "\",\"v\":";
    s += g_events[i].v;
    s += "}";
  }
  s += "]}";
  return s;
}

// Returns an HTTP-style code and fills message.
int startRun(int mode, long a, long b, long c, String& message) {
  if (app_busy()) {
    message = "busy";
    return 409;
  }
  unsigned long now = millis();
  // Clear the log only once the firmware has accepted the run, so a rejected
  // /run leaves the previous run's evidence and timebase intact.
  const int prevCount = g_count;
  const bool prevOverflow = g_overflow;
  const unsigned long prevRunStart = g_runStart;
  g_count = 0;
  g_overflow = false;
  g_runStart = now;
  if (!app_run(mode, a, b, c, now)) {
    g_count = prevCount;
    g_overflow = prevOverflow;
    g_runStart = prevRunStart;
    message = "arguments rejected by firmware";
    return 400;
  }
  g_runCounter++;
  message = "started";
  return 200;
}

void handleInfo() {
  String s = "{\"device\":\"";
  s += jsonEscape(g_device);
  s += "\",\"app\":\"";
  s += jsonEscape(g_app);
  s += "\",\"firmware_hash\":\"";
  s += jsonEscape(g_hash);
  s += "\",\"protocol\":";
  s += SENSORKIT_PROTOCOL;
  s += "}";
  sendJson(200, s);
}

void handleRun() {
  if (g_server.method() != HTTP_POST) {
    sendJson(405, "{\"ok\":false,\"error\":\"use POST\"}");
    return;
  }
  String message;
  int code = startRun((int)argLong("mode", SK_MODE_TEST), argLong("a", 0), argLong("b", 0),
                      argLong("c", 0), message);
  String s = "{\"ok\":";
  s += code == 200 ? "true" : "false";
  s += code == 200 ? ",\"run\":" : ",\"error\":\"";
  if (code == 200) {
    s += g_runCounter;
  } else {
    s += jsonEscape(message.c_str());
    s += "\"";
  }
  s += "}";
  sendJson(code, s);
}

void handleStop() {
  app_stop(millis());
  sendJson(200, "{\"ok\":true}");
}

void handleSerial() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch != '\n' && ch != '\r') {
      if (g_serialLine.length() < 80) g_serialLine += ch;
      continue;
    }
    String line = g_serialLine;
    g_serialLine = "";
    line.trim();
    if (line.length() == 0) continue;
    if (line == "stop") {
      app_stop(millis());
      Serial.println("ok stopped");
    } else if (line == "status") {
      Serial.println(statusJson());
    } else if (line.startsWith("run")) {
      int mode = 0;
      long a = 0, b = 0, c = 0;
      sscanf(line.c_str(), "run %d %ld %ld %ld", &mode, &a, &b, &c);
      String message;
      int code = startRun(mode, a, b, c, message);
      Serial.printf("%d %s\n", code, message.c_str());
    } else {
      Serial.println("commands: run <mode> <a> <b> <c> | stop | status");
    }
  }
}

}  // namespace

void sk_log(const char* event, long value) {
  if (g_count >= kMaxEvents) {
    g_overflow = true;
    return;
  }
  LogEvent& ev = g_events[g_count++];
  ev.t = millis() - g_runStart;
  strncpy(ev.e, event, sizeof(ev.e) - 1);
  ev.e[sizeof(ev.e) - 1] = '\0';
  ev.v = value;
  Serial.printf("[sk] t=%lu %s %ld\n", ev.t, ev.e, ev.v);
}

namespace SensorKit {

void begin(const char* deviceName, const char* appName, const char* firmwareHash,
           const char* wifiSsid, const char* wifiPassword) {
  g_device = deviceName;
  g_app = appName;
  g_hash = firmwareHash;

  bool connected = false;
  if (wifiSsid && wifiSsid[0]) {
    WiFi.mode(WIFI_STA);
    WiFi.begin(wifiSsid, wifiPassword);
    Serial.printf("[sk] connecting to %s", wifiSsid);
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
      delay(250);
      Serial.print(".");
    }
    Serial.println();
    connected = WiFi.status() == WL_CONNECTED;
  }
  if (connected) {
    Serial.printf("[sk] http://%s/  (or http://%s.local/)\n", WiFi.localIP().toString().c_str(),
                  deviceName);
  } else {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(deviceName, "sensorkit");
    Serial.printf("[sk] access point '%s' (password: sensorkit) -> http://%s/\n", deviceName,
                  WiFi.softAPIP().toString().c_str());
  }
  if (MDNS.begin(deviceName)) MDNS.addService("http", "tcp", 80);

  g_server.on("/info", handleInfo);
  g_server.on("/run", handleRun);
  g_server.on("/stop", handleStop);
  g_server.on("/status", []() { sendJson(200, statusJson()); });
  g_server.on("/log", []() { sendJson(200, logJson()); });
  g_server.onNotFound([]() { sendJson(404, "{\"ok\":false,\"error\":\"not found\"}"); });
  g_server.begin();
  Serial.printf("[sk] %s ready, firmware %s\n", appName, firmwareHash);
}

void handle() {
  g_server.handleClient();
  handleSerial();
  app_loop(millis());
}

}  // namespace SensorKit

#endif  // ARDUINO

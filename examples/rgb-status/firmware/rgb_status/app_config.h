// RGB Status tunable values.
#ifndef APP_CONFIG_H
#define APP_CONFIG_H
// How long each colour stays on during the self-test, in milliseconds.
#define COLOR_MS 1000
// Brightness of each colour, 0-255.
#define BRIGHTNESS 255
// Set to 1 if the LED's red and green legs are swapped compared with the
// R, G, B pin order in rgb_status.ino (common between LED brands).
#define SWAP_RED_GREEN 0
// Maximum number of self-test cycles per run.
#define MAX_CYCLES 5
#endif

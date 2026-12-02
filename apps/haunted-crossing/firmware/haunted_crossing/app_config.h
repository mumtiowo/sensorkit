// Haunted Crossing tunable values.
#ifndef APP_CONFIG_H
#define APP_CONFIG_H

// How long each light stays on, in milliseconds.
#define GREEN_MS 5000
#define YELLOW_MS 2000
#define RED_MS 5000

// Set to 1 if the LED module lights up when its pin is LOW
// (common-anode modules). Set to 0 if it lights up when the pin is HIGH.
#define LED_ACTIVE_LOW 0

// Maximum number of green-yellow-red cycles per run.
#define MAX_CYCLES 5

#endif

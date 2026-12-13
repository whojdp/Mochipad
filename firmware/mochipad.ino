/*
 * Mochipad - Minimal Wired USB-C Firmware
 * Target Board: Seeed Studio XIAO nRF52840 (Arduino / Adafruit TinyUSB core)
 *
 * Required Libraries (Arduino Library Manager):
 *   - Adafruit TinyUSB Library
 *   - Adafruit GFX Library
 *   - Adafruit SSD1306
 *
 * Verified Hardware Pinout (from SCH_Macropad_2026-12-13.json):
 *   - Matrix Rows (Cathodes via D1-D9): ROW0=D0, ROW1=D1, ROW2=D2
 *   - Matrix Cols (Switch pin 1):       COL0=D3, COL1=D6, COL2=D7
 *   - OLED I2C (128x32 SSD1306 @ 0x3C): SDA=D4,  SCL=D5
 *   - EC11 Rotary Encoder (SW10):       A=D8,    B=D10,   SW=D9
 *
 * Physical 3x3 Key Grid (Top-Left = SW1):
 *   [SW1 (R0,C0)]  [SW4 (R0,C1)]  [SW7 (R0,C2)]
 *   [SW2 (R1,C0)]  [SW5 (R1,C1)]  [SW8 (R1,C2)]
 *   [SW3 (R2,C0)]  [SW6 (R2,C1)]  [SW9 (R2,C2)]
 */

#include <Wire.h>
#include <Adafruit_TinyUSB.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// ---------------------------------------------------------------------------
// Pin Definitions (Verified against schematic & PCB)
// ---------------------------------------------------------------------------
constexpr uint8_t ROW_PINS[3] = { D0, D1, D2 };
constexpr uint8_t COL_PINS[3] = { D3, D6, D7 };

constexpr uint8_t ENC_PIN_A  = D8;   // SCK
constexpr uint8_t ENC_PIN_B  = D10;  // MOSI
constexpr uint8_t ENC_PIN_SW = D9;   // MISO

constexpr uint8_t OLED_WIDTH   = 128;
constexpr uint8_t OLED_HEIGHT  = 32;
constexpr uint8_t OLED_ADDRESS = 0x3C;

// ---------------------------------------------------------------------------
// Customizable Keymap (USB HID Keycodes)
// Edit these to customize what each key types!
// ---------------------------------------------------------------------------
constexpr uint8_t KEYMAP[3][3] = {
  { HID_KEY_1, HID_KEY_2, HID_KEY_3 },  // Row 0: SW1, SW4, SW7
  { HID_KEY_4, HID_KEY_5, HID_KEY_6 },  // Row 1: SW2, SW5, SW8
  { HID_KEY_7, HID_KEY_8, HID_KEY_9 }   // Row 2: SW3, SW6, SW9
};

const char* const KEY_LABELS[3][3] = {
  { "Key 1 (SW1)", "Key 2 (SW4)", "Key 3 (SW7)" },
  { "Key 4 (SW2)", "Key 5 (SW5)", "Key 6 (SW8)" },
  { "Key 7 (SW3)", "Key 8 (SW6)", "Key 9 (SW9)" }
};

// ---------------------------------------------------------------------------
// USB HID & OLED Objects
// ---------------------------------------------------------------------------
enum {
  RID_KEYBOARD = 1,
  RID_CONSUMER = 2
};

uint8_t const desc_hid_report[] = {
  TUD_HID_REPORT_DESC_KEYBOARD(HID_REPORT_ID(RID_KEYBOARD)),
  TUD_HID_REPORT_DESC_CONSUMER(HID_REPORT_ID(RID_CONSUMER))
};

Adafruit_USBD_HID usb_hid(desc_hid_report, sizeof(desc_hid_report), HID_ITF_PROTOCOL_KEYBOARD, 2, false);
Adafruit_SSD1306 oled(OLED_WIDTH, OLED_HEIGHT, &Wire, -1);

// ---------------------------------------------------------------------------
// State Tracking
// ---------------------------------------------------------------------------
bool keyState[3][3]        = {};
uint32_t keyDebounceMs[3][3] = {};
constexpr uint32_t DEBOUNCE_MS = 20;

uint8_t prevEncAB     = 0;
int8_t encAccum       = 0;
constexpr int8_t ENC_STEPS_PER_DETENT = 2;  // Adjust to 4 if each click skips two steps

bool encSwState       = false;
uint32_t encSwTimeMs  = 0;

bool oledReady        = false;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
void updateOled(const char* statusLine) {
  if (!oledReady) return;
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(1);
  oled.setCursor(0, 0);
  oled.println(F("Mochipad (USB-C)"));
  oled.drawFastHLine(0, 10, OLED_WIDTH, SSD1306_WHITE);
  oled.setCursor(0, 16);
  oled.println(statusLine);
  oled.display();
}

void sendKeyboardReport() {
  if (!TinyUSBDevice.mounted() || !usb_hid.ready()) return;

  uint8_t keycodes[6] = { 0 };
  uint8_t count = 0;

  for (uint8_t r = 0; r < 3; r++) {
    for (uint8_t c = 0; c < 3; c++) {
      if (keyState[r][c] && count < 6) {
        keycodes[count++] = KEYMAP[r][c];
      }
    }
  }
  usb_hid.keyboardReport(RID_KEYBOARD, 0, keycodes);
}

void sendConsumerClick(uint16_t usageCode) {
  if (!TinyUSBDevice.mounted() || !usb_hid.ready()) return;
  usb_hid.sendReport16(RID_CONSUMER, usageCode);
  delay(8);
  usb_hid.sendReport16(RID_CONSUMER, 0);
}

// ---------------------------------------------------------------------------
// Matrix & Encoder Scanning
// ---------------------------------------------------------------------------
void scanMatrix() {
  uint32_t now = millis();
  bool changed = false;
  const char* lastLabel = nullptr;

  for (uint8_t r = 0; r < 3; r++) {
    // Drive active row LOW; diodes conduct COL -> Switch -> Diode(A->K) -> ROW
    digitalWrite(ROW_PINS[r], LOW);
    delayMicroseconds(10);

    for (uint8_t c = 0; c < 3; c++) {
      bool pressed = (digitalRead(COL_PINS[c]) == LOW);
      if (pressed != keyState[r][c] && (now - keyDebounceMs[r][c] >= DEBOUNCE_MS)) {
        keyState[r][c] = pressed;
        keyDebounceMs[r][c] = now;
        changed = true;
        if (pressed) {
          lastLabel = KEY_LABELS[r][c];
        }
      }
    }

    digitalWrite(ROW_PINS[r], HIGH);
  }

  if (changed) {
    sendKeyboardReport();
    if (lastLabel != nullptr) {
      updateOled(lastLabel);
    }
  }
}

void scanEncoder() {
  static const int8_t QEM[16] = {
     0, -1,  1,  0,
     1,  0,  0, -1,
    -1,  0,  0,  1,
     0,  1, -1,  0
  };

  uint8_t currAB = ((uint8_t)(digitalRead(ENC_PIN_A) == HIGH) << 1) |
                   ((uint8_t)(digitalRead(ENC_PIN_B) == HIGH));

  if (currAB != prevEncAB) {
    encAccum += QEM[(prevEncAB << 2) | currAB];
    prevEncAB = currAB;

    if (encAccum >= ENC_STEPS_PER_DETENT) {
      encAccum = 0;
      sendConsumerClick(HID_USAGE_CONSUMER_VOLUME_INCREMENT);
      updateOled("Volume +");
    } else if (encAccum <= -ENC_STEPS_PER_DETENT) {
      encAccum = 0;
      sendConsumerClick(HID_USAGE_CONSUMER_VOLUME_DECREMENT);
      updateOled("Volume -");
    }
  }

  uint32_t now = millis();
  bool swPressed = (digitalRead(ENC_PIN_SW) == LOW);
  if (swPressed != encSwState && (now - encSwTimeMs >= 30)) {
    encSwState = swPressed;
    encSwTimeMs = now;
    if (swPressed) {
      sendConsumerClick(HID_USAGE_CONSUMER_MUTE);
      updateOled("Mute Toggle");
    }
  }
}

// ---------------------------------------------------------------------------
// Setup & Main Loop
// ---------------------------------------------------------------------------
void setup() {
  // Configure matrix pins
  for (uint8_t r = 0; r < 3; r++) {
    pinMode(ROW_PINS[r], OUTPUT);
    digitalWrite(ROW_PINS[r], HIGH);
  }
  for (uint8_t c = 0; c < 3; c++) {
    pinMode(COL_PINS[c], INPUT_PULLUP);
  }

  // Configure rotary encoder pins
  pinMode(ENC_PIN_A, INPUT_PULLUP);
  pinMode(ENC_PIN_B, INPUT_PULLUP);
  pinMode(ENC_PIN_SW, INPUT_PULLUP);
  prevEncAB = ((uint8_t)(digitalRead(ENC_PIN_A) == HIGH) << 1) |
              ((uint8_t)(digitalRead(ENC_PIN_B) == HIGH));

  // Start USB HID
  usb_hid.begin();

  // Start I2C OLED
  Wire.begin();
  if (oled.begin(SSD1306_SWITCHCAPVCC, OLED_ADDRESS)) {
    oledReady = true;
    updateOled("Ready");
  }
}

void loop() {
  scanMatrix();
  scanEncoder();
}

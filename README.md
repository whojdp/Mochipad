# Mochipad

Mochipad is a goated macropad made by a goated person, built from scratch in EasyEDA around the Seeed XIAO nRF52840.

## Basic Outline

Build arounf the SEEED XIAO, it has 9 tactile keys, a clickable roatary knob(tuff), and a screen on a custom 2 layed PCB. The top of the pcb is dedicated to inputs and the display, while the diodes and the XIAO is mounted on the back, later I've also added a on and off switch and an option to add battery later

## Why I Built It

I really wanted to make my first project and felt that macropad is the perfect palce to start, it took me around 12-13 hours to complete this and was really fun to make, even though it was a bit complicated a lol here n there but I managed. I have no regrets starting this

On the practical side, I now have a dedicated desk controller for everyday shortcuts, layer switching, media playback, and volume control via the rotary knob, with the OLED showing active layers or status info. All this is just for name sake ts gonna look soo tuff on my desk muhehehehehehehe AND I MADE IT

## Hardware & Technical Specs

* **Microcontroller:** Seeed XIAO nRF52840 (`102010448` / LCSC `C17209540`), bottom-mounted with USB-C flush at the top edge
* **Key Matrix:** 3x3 direct-solder Cherry MX switches (`MX1A-11NW`, `SW1` to `SW9`) with `1N4148W` SOD-123 switching diodes (`C2099`, `D1` to `D9`) wired `col2row` for full N-key rollover
* **Rotary Encoder:** ALPS Alpine EC11 (`EC11E18244AU` / LCSC `C202365`) with integrated push-button switch
* **Display:** 0.91" I2C OLED module (`HS91L02W2C01` / LCSC `C5248081`)
* **PCB:** 2-layer FR-4 (Purple, 1.6 mm, LeadFree HASL), `66 x 90 mm` rounded portrait outline, 0 DRC errors
* **Power & Connectivity:** Wired USB-C build (`J1` JST-PH battery connector and `SW11` slide switch footprints exist on the PCB but are left unpopulated / DNP)
* **Enclosure:** Custom 3D-printed 9600 Resin White two-piece case (`Bottom_Tray` + `Top_Faceplate` with integrated 1.5 mm switch plate) and matching knurled rotary knob, fastened with 4x `M2 x 16mm` screws and 4x 8 mm self-adhesive rubber feet
* **Assembly:** `D1` to `D9` SMD diodes assembled on the bottom side via JLCPCB Economic PCBA; `U1` (XIAO), `SW1`–`SW9`, `SW10`, and `OLED1` hand-soldered

### Pinout

| XIAO Pin | MCU Pin | Net | Function |
| :--- | :--- | :--- | :--- |
| `D0` | `P0.02` | `ROW0` | Matrix Row 0 (`SW1`, `SW4`, `SW7` via `D1`–`D3`) |
| `D1` | `P0.03` | `ROW1` | Matrix Row 1 (`SW2`, `SW5`, `SW8` via `D4`–`D6`) |
| `D2` | `P0.28` | `ROW2` | Matrix Row 2 (`SW3`, `SW6`, `SW9` via `D7`–`D9`) |
| `D3` | `P0.29` | `COL0` | Matrix Column 0 (`SW1` to `SW3`) |
| `D4` | `P0.04` | `SDA` | OLED I2C Data |
| `D5` | `P0.05` | `SCL` | OLED I2C Clock |
| `D6` | `P1.11` | `COL1` | Matrix Column 1 (`SW4` to `SW6`) |
| `D7` | `P1.12` | `COL2` | Matrix Column 2 (`SW7` to `SW9`) |
| `D8` | `P1.13` | `SCK` | Rotary Encoder Pin A |
| `D9` | `P1.14` | `MISO` | Rotary Encoder Push Switch (Pin E) |
| `D10` | `P1.15` | `MOSI` | Rotary Encoder Pin B |
| `3V3` / `GND` | Power | `3V3` / `GND` | OLED Power & Encoder Common (`C`, `D`) |

## PCB Design Highlights

* **Bottom-mounted XIAO:** Tucking `U1` underneath the right side of the OLED kept the top edge clean and cut down overall board height without overlapping the OLED header pins.
* **RF Keepout Clearance:** Tracks were manually routed outside the bottom strip of the XIAO (around the NFC/antenna area) to avoid detuning the 2.4 GHz ceramic antenna.
* **Compact Diode Placement:** All nine SMD `1N4148W` diodes sit on the bottom layer directly beneath each switch footprint to keep routing short and tidy.

## Firmware

A starter wired USB-C Arduino sketch is located at [`firmware/mochipad.ino`](firmware/mochipad.ino). It uses the verified pinout above with `Adafruit_TinyUSB` and `Adafruit_SSD1306` to handle:
- 3x3 key matrix scanning (`D0`–`D2` rows driven `LOW`, `D3`/`D6`/`D7` columns read via `INPUT_PULLUP`) sending customizable USB HID keypresses
- EC11 rotary encoder (`D8`, `D10`, `D9`) for system volume up/down and mute toggle
- 0.91" I2C OLED (`D4`/`D5`, address `0x3C`) displaying the active keypress or encoder action

## Screenshots & Renders

### Enclosure & Full Assembly
![Mochipad Full Assembly](screenshots/enclosure-assembly.png)
![Mochipad Exploded Stack-Up](screenshots/enclosure-exploded.png)
![Mochipad Rear-Right View](screenshots/enclosure-rear-right.png)
![Mochipad Bottom Tray](screenshots/enclosure-bottom.png)

### Schematic & PCB
![Schematic](screenshots/schematic.png)
![PCB 2D Layout](screenshots/pcb-2d-layout.png)
![PCB 3D Front](screenshots/pcb-3d-front.png)
![PCB 3D Back](screenshots/pcb-3d-back.png)

## Repository Structure

```text
Mochipad/
├── .gitignore
├── LICENSE
├── README.md
├── bom.csv
├── bom/
│   ├── BOM.csv
│   └── pcba/
│       ├── BOM_D1-D9_PCBA.csv
│       └── CPL_D1-D9_PCBA.csv
├── cad/
│   ├── Bottom_Tray.step
│   ├── Bottom_Tray.stl
│   ├── Full_Assembly.step
│   ├── Knob.step
│   ├── Knob.stl
│   ├── Top_Faceplate.step
│   ├── Top_Faceplate.stl
│   └── generate_mochipad_cad.py
├── firmware/
│   └── mochipad.ino
├── pcb/
│   ├── PCB_PCB_Macropad-copy_2026-12-13.json
│   ├── SCH_Macropad_2026-12-13.json
│   └── gerbers.zip
└── screenshots/
    ├── enclosure-assembly.png
    ├── enclosure-bottom.png
    ├── enclosure-exploded.png
    ├── enclosure-preview.png
    ├── enclosure-rear-right.png
    ├── pcb-2d-layout.png
    ├── pcb-2d-top.png
    ├── pcb-3d-back.png
    ├── pcb-3d-front.png
    └── schematic.png
```

## Bill of Materials (BOM)

| Item | Quantity | Unit Price | Total Price | Link | Notes |
| :--- | :---: | :---: | :---: | :--- | :--- |
| Custom 2-Layer PCB + D1–D9 Bottom-Side PCBA (JLCPCB) | 1 | $33.20 | $33.20 | [JLCPCB](https://jlcpcb.com/) | Purple FR-4, 1.6mm, LeadFree HASL, Qty 5 PCBs ($5.20) + Qty 5 bottom-side Economic PCBA ($18.89) + India shipping ($9.11) |
| `1N4148W` SOD-123 Switching Diodes (`D1`–`D9`, LCSC `C2099`) | 9 | $0.00 | $0.00 | [LCSC C2099](https://www.lcsc.com/product-detail/C2099.html) | Included in JLCPCB PCBA quote ([`bom/pcba/BOM_D1-D9_PCBA.csv`](bom/pcba/BOM_D1-D9_PCBA.csv)) |
| 3D Printed Enclosure & Knob (JLC3DP 9600 Resin White) | 1 | $12.67 | $12.67 | [JLC3DP](https://jlc3dp.com/) | `Top_Faceplate.step` ($1.12) + `Bottom_Tray.step` ($2.12) + `Knob.step` ($0.32) = $3.56 + $9.11 UPS India shipping (General Sanding) |
| Seeed XIAO nRF52840 (`U1`, `102010448` / LCSC `C17209540`) | 1 | $10.89 | $10.89 | [LCSC C17209540](https://www.lcsc.com/product-detail/C17209540.html) | Bottom-mounted MCU for wired USB-C build (LCSC $10.8863) |
| 0.91" 128x32 I2C OLED Module (`OLED1`, `HS91L02W2C01` / LCSC `C5248081`) | 1 | $2.31 | $2.31 | [LCSC C5248081](https://www.lcsc.com/product-detail/C5248081.html) | 4-pin I2C OLED display (LCSC $2.3098) |
| ALPS EC11 Rotary Encoder w/ Push Switch (`SW10`, `EC11E18244AU` / LCSC `C202365`) | 1 | $2.39 | $2.39 | [LCSC C202365](https://www.lcsc.com/product-detail/C202365.html) | Top-mounted rotary encoder w/ push switch |
| Cherry MX Black Switches (`SW1`–`SW9`, 10-pack) | 1 | $3.63 | $3.63 | [NeoMacro](https://neomacro.in/products/cherry-mx-switches) | 9 used + 1 spare; ₹335 INR/pack (~$3.63 USD at ₹92.38/USD); `MX1A-11NW` footprint compatible |
| 1u DSA Blank PBT Keycaps (10-pack, Black or Grey) | 1 | $1.84 | $1.84 | [NeoMacro](https://neomacro.in/products/dsa-blank-keycaps) | 9 used + 1 spare; ₹170 INR/pack (~$1.84 USD at ₹92.38/USD) |
| M2 x 16mm Phillips Pan Head SS 304 Screws | 4 | $0.03 | $0.12 | [OnlyScrews](https://onlyscrews.in/products/m2-x-16mm-phillips-pan-head-ss-304-screw-dia-2mm-length-16mm) | Matches 12.7mm counterbore-to-PCB stack + 4.0mm blind boss; ₹2.80 INR each (₹11.20 total) |
| 8mm Self-Adhesive Rubber Feet (`4436`) | 4 | $0.06 | $0.24 | [Sunrom](https://www.sunrom.com/p/rubber-feet) | Fits 8.5mm x 0.6mm bottom tray recesses; ₹5.43 INR each (₹21.72 total) |
| JST-PH 2.0mm 2-Pin SMD Socket (`J1`, `WAFER-PH2.0-2PWB` / LCSC `C3029440`) — DNP | 0 | $0.00 | $0.00 | [LCSC C3029440](https://www.lcsc.com/product-detail/C3029440.html) | Unpopulated / DNP; PCB footprint unused in wired USB-C build |
| Slide Power Switch (`SW11`, `MSK12C02` / LCSC `C431540`) — DNP | 0 | $0.00 | $0.00 | [LCSC C431540](https://www.lcsc.com/product-detail/C431540.html) | Unpopulated / DNP; PCB footprint unused in wired USB-C build |
| **Total** | — | — | **$67.29** | — | Includes JLCPCB & JLC3DP India shipping; excludes LCSC/domestic shipping |

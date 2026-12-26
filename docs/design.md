# Stackable robot kit: design notes

Status: **draft 0.1**. Schematics are complete and parts are placed. **No board is routed yet**, and nothing has been built or tested.

## Boards

| Project | Size (mm) | Does | I2C address |
|---|---|---|---|
| [power](../power/) | 100 x 74 | LiFePO4 charger and protection, 5 V about 4 A, 3V3 2 A, battery monitor | 0x10 |
| [compute](../compute/) | 100 x 74 | ESP32-S3-WROOM-1-N16R8 (module family of the [Robopoly arm kit](https://github.com/Robopoly/kit_bras_robotique)), USB-C, sensor plugs | |
| [sense](../sense/) | 100 x 74 | 6 IR proximity channels | 0x11 |
| [line](../line/) | 80 x 24 | 6 ITR9909 floor sensors, screwed under the base | 0x12 |
| [drive](../drive/) | 100 x 100 | Base: 18650 holder, 2 motors with encoders | |
| [servo](../servo/) | 100 x 74 | 8 servos and 2 extra motors | 0x40 |
| [light](../light/) | 100 x 74 | Ring of 12 WS2812, output for a second chain | |

Stack boards share four M3 holes at (4,4), (96,4), (4,70), (96,70), a 10 mm pen hole at (50,37) and the 2x12 connector centred at (50,4.5). On the drive base, the strip behind y = 74 holds the battery.

## Stack connector (J1)

| Pins | Signal |
|---|---|
| 1-3 | 5 V |
| 4-8 | GND |
| 9 | 3V3 |
| 10 | WS2812 data |
| 11, 12 | SDA, SCL |
| 13-16 | M1A, M1B, M2A, M2B |
| 17-20 | ENC1A, ENC1B, ENC2A, ENC2B |
| 21-24 | IO1 to IO4 (ESP32 GPIO 1, 2, 4, 5) |

Solder jumpers (open by default): IO1 battery voltage (power), IO2 IR LEDs (sense), IO3 second LED chain (light).

## Track widths

Set as net classes in each project (1 oz copper, outer layer).

| Class | Width (mm) | Nets |
|---|---|---|
| Battery_7A | 4.0 | cell, VBAT, boost switch node |
| 5V_4A | 2.0 | 5 V |
| Charge_2A | 1.0 | USB input and charger |
| Motor_1A | 0.6 | motors, IR LED banks |
| Logic_Power | 0.6 | 3V3 |
| GND | 0.5 | plus a ground pour on both sides |
| Default | 0.25 | signals |

The wide classes cannot enter the pads of fine-pitch chips. Draw those parts as copper zones.

## Soldering for students

| Board | Joints |
|---|---|
| power | 33 |
| compute | 40 |
| sense | 48 |
| line | 28 |
| drive | 50 |
| servo | 56 |
| light | 30 |
| All | 285 |

A driving robot (power, compute, drive) is 123 joints. All SMD parts are placed by JLC, on the top side only.

## To check before ordering

* **Route the boards.** Start with the power board and follow the TPS61088 datasheet layout; the placement there is automatic and needs rework.
* **Land patterns:** AON7423 and CSD16340Q3 use a PowerDI3333 footprint. Compare with both datasheets.
* **Phototransistor PT333-3B:** pad 1 (square) is wired as collector. Confirm with the datasheet.
* **ITR9909 footprint:** drawn from the Everlight package drawing. Print at 1:1 and check with a part.
* **Motor connector:** wire order is M+, GND, A, B, VCC, M-. Motors differ.
* **Motor bracket, caster and line sensor holes:** positions are assumed. Fit them to the parts you buy.
* **Stack spacing:** the screw terminals and capacitors are about 14 mm tall, so use 15 mm standoffs or more, with long-pin stacking headers. These are not sold by JLC.
* **Arm:** the two M2 holes copy the spacing of the arm kit board (47.25 x 24 mm). Its printed base is 120 x 120 mm, so check how it sits on the stack.
* **Stock:** TPS61088 (C87357) and the 18650 holder (C5290175) do not cover 1000 kits.

Costs: [costs.md](costs.md).

# Sensor box

Case for the noise sensor, meant for a window, balcony, pole or wall. Inside: an ESP32 DevKit, an INMP441 microphone and a LiPo battery.
The microphone and the USB port face down and the lid has an inner collar, so rain does not get in.

| File | Part |
|---|---|
| `box_body.stl` | body with mounts on the back and holders for the electronics |
| `box_lid.stl` | lid with the recessed logo (volume bars) |

Assembled size: 69.7 x 63.2 x 37.4 mm. About 48 g of filament (0.2 mm layers, 2 walls, 10% gyroid infill).
Print the body with its back on the bed and the lid logo down, without supports
(automatic supports would end up inside the strap tunnels and holes).

## Parts

| Qty | Part | Notes |
|---|---|---|
| 1 | ESP32 DevKit (30 or 38 pin) | micro-USB or USB-C |
| 1 | INMP441 microphone (I2S) | round module, 14 mm |
| 1 | LiPo 3.7 V 300 mAh (602030) | 30 x 20 x 6 mm; enough for a demo of a few hours |
| 1 | 3.3 V LDO regulator, at least 500 mA (e.g. AP2112K, ME6211) | plus a 100-470 uF capacitor |
| 4 | M3x8 screws | screwed straight into the plastic |
| 1 | cable tie 2.5-3 mm | holds the ESP32 |
| optional | 4 neodymium magnets 10 x 3 mm | for metal poles and signs |

Mounting on the back: two tunnels for straps up to 14 mm (pole, pipe, railing), a centring groove,
two keyholes for wall screws (head up to 8.5 mm) and four magnet pockets.

## Assembly

1. Glue the microphone into the round seat in the bottom, sound port down over the hole. Keep glue away from the port.
2. Stand the ESP32 on the two ribs with USB down into its opening and fix it with the cable tie.
3. Wire the microphone (below) and the battery through the regulator.
4. Press the battery into its clip holder and screw the lid on.
5. Outdoors: foam tape on the lid collar, a sound-permeable membrane over the microphone hole, tape over the USB port.

INMP441 to ESP32: VDD to 3V3, GND to GND, L/R to GND (left channel), SCK, WS and SD to the GPIOs set in the firmware
(see [firmware/README.md](../../firmware/README.md)). Do not use GPIO6-GPIO11, they belong to the flash.

**Power:** a charged LiPo has 4.2 V and the ESP32 3V3 pin takes at most 3.6 V, so never connect the battery to 3V3 directly.
Use an LDO rated for at least 500 mA: Wi-Fi transmit peaks reach about 400-500 mA, and 250 mA parts (MCP1700, HT7333) cause resets.
The DevKit's own regulator on VIN needs about 4.4 V, so it does not work well from a LiPo.
There is no charger in the box; a flat battery is swapped for a charged one.

## Limits

- Readings are not calibrated, so they are relative levels, not dB SPL. The INMP441 noise floor is about 33 dBA,
  so quieter places (a bedroom at night) show as "< 33 dB".
- The battery lasts a few hours with Wi-Fi always on. That is fine for a demo; days of work would need deep sleep and a bigger cell.

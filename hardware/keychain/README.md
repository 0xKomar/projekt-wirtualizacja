# Keychain display

Keychain with a round 1.28" touch screen (240 x 240 px) that shows data from the project API,
for example the noise level at the nearest sensor. Board: Waveshare ESP32-S3-Touch-LCD-1.28.
It only reads public `GET` endpoints, so it needs no device key.

| File | Part |
|---|---|
| `keychain_body.stl` | body with the screen bezel, USB-C opening and key ring loop |
| `keychain_lid.stl` | back lid with the battery holder and the recessed logo |
| `keychain_lid_color_bottom.stl`, `_middle.stl`, `_top.stl` | optional colour inlays for the logo bars (e.g. green, yellow, red) |

Size: 44 mm across, 17.7 mm thick, 58 mm long with the loop. About 10 g of filament (0.2 mm layers, 2-3 walls, 10-15% infill).
Print the body with the loop side on the bed and the lid logo down, without supports.
For one colour print only the body and the lid (the logo is a 0.6 mm recess).
For colours, load the lid and the three inlays together as one multi-part object and give each part its own filament;
the colour changes only in the first three layers.

## Parts

| Qty | Part | Notes |
|---|---|---|
| 1 | Waveshare ESP32-S3-Touch-LCD-1.28 | round board, 38.5 mm, built-in LiPo charger |
| 1 | LiPo 3.7 V 300 mAh (602030) | MX1.25 plug |
| 1 | M2x6 screw | into the plastic of the loop |
| 1 | key ring | through the 4.5 mm hole |
| optional | Kapton tape or foam | between the battery and the board |

## Assembly

1. Push the board in from the back, screen first: USB-C into the side opening at an angle, then press the other side.
   Five ribs hold it; sand them lightly if it is too tight.
2. Check the battery polarity: the red wire must go to "+" on the board (cheap MX1.25 plugs are sometimes reversed).
   Press the battery into the lid holder and plug it in.
3. Put Kapton or foam on the battery, slide the lid tab into the slot, press the top and fix it with the M2 screw.

The battery charges over USB-C without opening the case. With the screen and Wi-Fi always on it lasts about 2-3 hours (estimate),
so the screen should switch off after a few seconds and wake on a tap or a shake (the board has an IMU).
The board height (screen 3.4 mm above the PCB, parts 3.6 mm below) is assumed from the drawings; adjust the model if the board does not sit flush.

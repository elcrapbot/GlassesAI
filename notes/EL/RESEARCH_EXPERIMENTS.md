# HeyCyan Research Experiments

Date: 2026-03-15

## Objective

Close the remaining protocol gaps with targeted evidence instead of broader reverse-engineering.

## Experiment 1: Transfer Mode Capture

### Question

What is the exact write and notify pair for transfer activation and IP readiness?

### Tools

- Android Bluetooth HCI snoop
- or Linux `btmon`
- `adb pull /sdcard/btsnoop_hci.log`
- Wireshark
- `logcat`

### Method

1. Connect the glasses over BLE.
2. Trigger exactly one transfer-mode action from the official app or demo app.
3. Save the raw write frame and all notify frames in order.
4. Correlate BLE frames with app logs.

### Prediction

- The write will be a big-data frame beginning with `0xBC`, command type `0x41`, and inner payload `[0x02, 0x01, 0x04]`.
- The notify path will include either:
  - an IP-ready signal consistent with `loadData[6] == 0x08`, or
  - a noisy P2P error signal consistent with `loadData[6] == 0x09`.

### Why

Android demo code and prior extraction already map transfer mode to `glassesControl([0x02, 0x01, 0x04])`.

### Success Criteria

- One clean write frame
- All notify frames in order
- Timestamped correlation with logs

## Experiment 2: Battery Read Capture

### Question

What is the exact wire format for `syncBattery()` and its response?

### Tools

- Android Bluetooth HCI snoop
- or Linux `btmon`
- Wireshark

### Method

1. Trigger battery read exactly once.
2. Save the write and matching notify response.
3. Preserve the full frame, not just guessed payload bytes.

### Prediction

- The write will be a big-data frame with command type `0x42`.
- The response will contain battery and charging state at full-frame byte positions `6` and `7` as seen by the Android parser.

### Why

`LargeDataHandler.syncBattery()` and `BatteryResponse.acceptData()` already expose those positions.

### Success Criteria

- One write frame
- One matching notify frame
- Confirmation whether the logging layer exposes the full `0xBC` envelope or only inner payload

## Experiment 3: MAC Retrieval Capture

### Question

Is MAC returned by a dedicated getter path or inside a glass-control response family?

### Tools

- Android Bluetooth HCI snoop
- or Linux `btmon`
- Wireshark
- `logcat`

### Method

1. Trigger MAC retrieval exactly once.
2. Capture the write and notify response.
3. Compare the response shape against:
  - a dedicated getter path, or
  - the older `GlassModelControlResp` path that formats six in-body MAC bytes.

### Prediction

- Either a dedicated big-data command will appear, or
- the notify will align with the older control-response family that carries six MAC bytes.

### Why

The SDK exposes `getDeviceMacAddress`, but extracted Android response classes also show a control-family MAC formatter.

### Success Criteria

- One canonical MAC request/response pair
- Decision on which parser family owns MAC behavior

## Experiment 4: Heartbeat Cadence and Failure Behavior

### Question

What is the actual heartbeat payload, cadence, and failure mode when heartbeat stops?

### Tools

- Android Bluetooth HCI snoop
- or Linux `btmon`
- `logcat`
- stopwatch or timed notes

### Method

1. Start a voice or assistant-related flow.
2. Capture for 60 to 90 seconds.
3. Record recurring heartbeat writes.
4. If possible, repeat while suppressing heartbeat and observe session behavior.

### Prediction

- Heartbeat writes will use big-data command type `0x45` and inner payload `[x, 0x01]`.
- Missing heartbeat will cause voice or assistant state to stall, time out, or disconnect.

### Why

The SDK method body is explicit, and the iOS header states heartbeat keeps voice alive.

### Success Criteria

- Observed heartbeat cadence
- One or more heartbeat frames
- Behavioral difference with and without heartbeat

## Experiment 5: Full Decompilation Pass

### Question

Which hidden builders, dispatch paths, and parser registrations still matter for transfer, MAC, heartbeat, media, and AI voice?

### Tools

- `jadx`
- `cfr`
- JDK `javap`
- `apktool`

### Method

1. Install or stage Java decompilation tools on YeOldeBot.
2. Decompile the AAR and official app artifacts.
3. Inspect:
   - `LargeDataHandler`
   - `CommandHandle`
   - `BigDataBeanFactory`
   - official app call sites around transfer, media, MAC, and voice
4. Record concrete payload builders and callback dispatch logic.

### Prediction

- This will reveal the remaining builder and parser details faster than additional blind capture.

### Why

Bytecode extraction has already produced high-value results; a proper decompiler should close the remaining gaps.

### Success Criteria

- Readable method bodies for the missing protocol areas
- Concrete links from public SDK method names to payload builders and response classes

## Experiment 6: USB HID Characterization

### Question

Does USB expose anything beyond HID keyboard, mouse, and consumer-control behavior?

### Tools

- `usbhid-dump`
- `hid-recorder`
- `evtest`
- `usbmon`

### Method

1. Observe the YICHIP USB device while pressing buttons or changing device modes.
2. Capture HID reports and USB traffic.
3. Check whether transfer mode changes the USB profile.

### Prediction

- USB will remain a HID path only and will not expose media transfer or serial-style control.

### Why

The device enumerates as HID keyboard and mouse, not as storage or serial.

### Success Criteria

- Confirm whether USB can be ignored for core protocol work
- Note any unexpected mode switch or vendor report stream

## Execution Order

1. Transfer mode capture
2. Battery read capture
3. MAC retrieval capture
4. Heartbeat capture
5. Full decompilation pass
6. USB HID characterization

## Dependencies To Stage

- `adb`
- `wireshark`
- `tshark`
- `bluez` / `btmon`
- `openjdk`
- `jadx`
- `apktool`
- `tcpdump`
- `evtest`
- `usbhid-dump`
- `hid-recorder` or equivalent HID capture helper

## Notes

- Preserve full frames exactly as seen.
- Do not trim leading `0xBC` envelope bytes if they are visible.
- Always record timestamps and action labels.

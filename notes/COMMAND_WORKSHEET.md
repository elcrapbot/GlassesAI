# HeyCyan Command Worksheet

## Purpose

Track the mapping between public SDK methods, likely request builders, likely response classes, and known fields.

## Known Transport

- Service UUID: `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e`
- Write characteristic: `6e400002-b5a3-f393-e0a9-e50e24dcca9e`
- Notify/read characteristic: `6e400003-b5a3-f393-e0a9-e50e24dcca9e`

## Possible Secondary Transport

`LargeDataHandler` string extraction indicates a second service family used by its write path:

- Service UUID: `de5bf728-d711-4e47-af26-65e3012a5dc7`
- Notify characteristic: `de5bf729-d711-4e47-af26-65e3012a5dc7`
- Write characteristic: `de5bf72a-d711-4e47-af26-65e3012a5dc7`

Working assumption:

- high-level big-data commands may use `de5b...`
- lower-level or other SDK operations may use `6e40...`
- evidence:
  - `LargeDataHandler.getWriteRequest` references `SERIAL_PORT_CHARACTER_WRITE`
  - `CommandHandle.getWriteRequest` references `UUID_SERVICE` and `UUID_WRITE`

This must be validated against hardware.

## High-Level Method Map

### Battery

- Public names:
  - `getDeviceBattery`
  - `syncBattery`
- Likely response class:
  - `BatteryResponse`
- Known parsed fields:
  - `battery`
  - `charging`
- Current status:
  - action code: `66`
  - request payload: `00 00`
  - frame format known
  - response fields and offsets known

### Version / Device Info

- Public names:
  - `getDeviceVersionInfo`
  - `syncDeviceInfo`
- Likely response class:
  - `DeviceInfoResponse`
- Known parsed fields:
  - `hardwareVersion`
  - `firmwareVersion`
  - `wifiHardwareVersion`
  - `wifiFirmwareVersion`
- Current status:
  - action code: `67`
  - request payload: `00 00`
  - response length table and string offsets known

### MAC Address

- Public names:
  - `getDeviceMacAddress`
- Likely response path:
  - `ClassBluetoothResponse`
- Known parsed fields:
  - `btAddress`
  - `btName`
- Current status:
  - likely action code: `46`
  - likely request payload: `00`
  - response offsets known
  - likely routed through classic-Bluetooth response path rather than a dedicated MAC-only response class

### Media Counts / Transfer State

- Public names:
  - `getDeviceMedia`
  - `glassesControl`
- Likely request class:
  - `GlassModelControl`
- Likely response class:
  - `GlassModelControlResponse`
- Known parsed fields in response:
  - `dataType`
  - `glassWorkType`
  - `imageCount`
  - `videoCount`
  - `recordCount`
  - `p2pIp`
  - `errorCode`
  - `workTypeIng`
  - `videoAngle`
  - `videoDuration`
  - `otaStatus`
  - `recordAudioDuration`
- Current status:
  - action code: `65`
  - request bytes passed in as raw `subData`
  - response `dataType` parsing known
  - likely central class for transfer mode and media counts
  - confirmed subcommands:
    - `[0x02, 0x01, 0x01]` photo
    - `[0x02, 0x01, 0x02]` video
    - `[0x02, 0x01, 0x04]` transfer mode / Wi-Fi P2P bring-up
    - `[0x02, 0x01, 0x08]` audio
    - `[0x02, 0x01, 0x0B]` assistant stop
    - `[0x02, 0x01, 0x0F]` reset P2P
    - `[0x02, 0x04]` media counts query

### Wi-Fi / OTA URL Push

- Public names:
  - `writeIpToSoc`
  - `sendOTAFileLink`
- Likely request class:
  - `WifiInfoReq`
- Known request-side behavior:
  - constructed from a string
  - encoded as UTF-8 bytes
  - concatenated into `mData`
- Current status:
  - action code: `0xFC` (`-4`)
  - payload structure known: `02 <len> <utf8_bytes...>`
  - strong candidate for OTA URL push and IP write paths

### Time Sync

- Public names:
  - `setupDeviceDateTime`
  - `syncTime`
- Likely request class:
  - `SyncTime`
- Likely response class:
  - `SyncTimeResponse`
- Known request-side behavior:
  - uses calendar/time zone/locale
  - uses BCD conversion
  - embeds language code
- Current status:
  - action code: `64`
  - request structure known at field level
  - response fields not yet meaningful

### AI Voice

- Public names:
  - `aiVoiceWake`
  - `aiVoicePlay`
  - `setAISpeekModel`
- Likely response classes:
  - `GlassesAiVoiceRsp`
  - `GlassesAiVoicePlayStatusRsp`
- Known parsed fields:
  - `open`
  - `status`
- Current status:
  - action codes:
    - `68` voice read/write
    - `72` voice play status
  - read/write payload patterns known
  - response field names known

### Wear Detection / Feature Support

- Public names:
  - `wearCheck`
  - `wearFunctionSupport`
  - `getWearingDetection`
  - `setWearingDetection`
- Likely response classes:
  - `GlassesWearRsp`
  - `GlassesTouchSupportRsp`
- Known parsed fields:
  - `open`
  - `glassesModel`
  - `translationSupport`
  - `wearCheckSupport`
  - `volumeControl`
- Current status:
  - action codes:
    - `70` wear read/write
    - `71` feature support
  - payload patterns known
  - response field names known

## Raw Evidence References

- Android AAR extracted classes:
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/Constants.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/LargeDataHandler.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/CommandHandle.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/bean/WifiInfoReq.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/bean/GlassModelControl.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/bean/SyncTime.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/BatteryResponse.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/DeviceInfoResponse.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/GlassModelControlResponse.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/GlassesAiVoiceRsp.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/GlassesAiVoicePlayStatusRsp.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/GlassesWearRsp.class`
  - `/tmp/heycyan_classes/com/oudmon/ble/base/communication/bigData/resp/GlassesTouchSupportRsp.class`

## Next Extraction Targets

- isolate MAC-response class
- isolate media-count request path in `LargeDataHandler`
- identify whether `glassesControl([0x02,0x01,0x04])` maps directly into `GlassModelControlResponse.p2pIp`
- identify command framing and checksum path from `getWriteRequest`

## Modification Priorities

- Priority 1:
  - read-only device introspection over the big-data path
  - battery, version, MAC, feature support
- Priority 2:
  - transfer mode and media enumeration
  - `glassesControl`
  - `media.config`
- Priority 3:
  - AI voice/session control
  - heartbeat
  - GPT upload and playback status
- De-prioritized:
  - generic BLE examples that assume `fff1/fff2`
  - more broad HeyCyan repo hunting without new protocol evidence

## Architecture Consequences

- The first modifiable control surface is not the AI path. It is `glassesControl`.
- The first practical end-to-end modification target is:
  - connect over BLE
  - issue `glassesControl([0x02,0x01,0x04])`
  - wait for transfer/IP state
  - fetch `media.config`
- The second modifiable control surface is the assistant/session layer:
  - AI wake/read via `68`
  - heartbeat via `69`
  - play status via `72`
  - GPT upload via `89`

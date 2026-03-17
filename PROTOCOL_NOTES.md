# GlassesAI Protocol Notes

## Confirmed Facts

- BLE service UUID:
  - `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e`
- BLE write characteristic:
  - `6e400002-b5a3-f393-e0a9-e50e24dcca9e`
- BLE notify/read characteristic:
  - `6e400003-b5a3-f393-e0a9-e50e24dcca9e`
- Transfer endpoints:
  - `http://<ip>/files/media.config`
  - `http://<ip>/files/<filename>`

## Additional Transport Clue

- `LargeDataHandler` appears to build writes against the `SERIAL_PORT_SERVICE` UUID family:
  - service: `de5bf728-d711-4e47-af26-65e3012a5dc7`
  - notify: `de5bf729-d711-4e47-af26-65e3012a5dc7`
  - write: `de5bf72a-d711-4e47-af26-65e3012a5dc7`
- This suggests the SDK may use more than one BLE service family:
  - `6e40...` for one control path
  - `de5b...` for the large-data / high-level command path
- This is not yet validated on hardware, but it is strongly indicated by `LargeDataHandler.getWriteRequest`.
- `CommandHandle` appears to build writes against the `6e40...` family:
  - service `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e`
  - write `6e400002-b5a3-f393-e0a9-e50e24dcca9e`
- Working model:
  - `CommandHandle` = lower-level / classic command path on `6e40...`
  - `LargeDataHandler` = big-data / higher-level command path on `de5b...`
- This dual-path model still needs hardware validation.

## Known SDK Surface

- `syncBattery`
- `syncDeviceInfo`
- `glassesControl`
- `writeIpToSoc`
- `syncHeartBeat`
- `aiVoiceWake`
- `aiVoicePlay`
- `wearCheck`
- `getDeviceMacAddress`
- `getDeviceMedia`
- `openWifiWithMode`
- `getDeviceWifiIP`

## Confirmed Big-Data Action Codes

- `46` -> classic Bluetooth / MAC path
- `64` -> sync time
- `65` -> glasses control
- `66` -> battery
- `67` -> device info
- `68` -> AI voice
- `69` -> heartbeat
- `70` -> wear detection
- `71` -> wear support
- `72` -> AI voice play status
- `81` -> volume control
- `82` -> speak sound switch
- `89` -> GPT upload
- `115` -> device notify
- `-3` (`0xFD`) -> picture thumbnails
- `-4` (`0xFC`) -> OTA / Wi-Fi info write path

## Confirmed Big-Data Frame Format

`LargeDataHandler.addHeader(cmdId, data)` builds:

- byte `0`: `0xBC`
- byte `1`: command ID
- bytes `2..3`: payload length
- bytes `4..5`: CRC16 of payload
- bytes `6..`: payload bytes

Special case:

- if payload is empty, bytes `4..5` are set to `0xFF 0xFF`

## Confirmed Request Payloads

- battery (`66`):
  - payload: `00 00`
- device info (`67`):
  - payload: `00 00`
- classic Bluetooth / MAC (`46`):
  - payload: `00`
- wear support (`71`):
  - payload: `01 00`
- AI voice read (`68`, read mode):
  - payload: `01 00`
- AI voice write (`68`, write mode):
  - payload: `02 <0|1>`
- wear read (`70`, read mode):
  - payload: `01 00`
- wear write (`70`, write mode):
  - payload: `02 <0|1>`
- heartbeat (`69`):
  - payload: `<type> 01`
- thumbnails (`0xFD`):
  - payload: `01 <index_lo> <index_hi>`
- OTA / Wi-Fi info write (`0xFC`):
  - payload from `WifiInfoReq`
  - structure: `02 <utf8_length> <utf8_bytes...>`
- volume read (`81`):
  - payload: `01`
- volume write (`81`):
  - payload:
    - `02`
    - music triple
    - `02`
    - call triple
    - `03`
    - system triple
    - current volume type

## Confirmed `glassesControl` Subcommands

- `glassesControl` is command `65` on the big-data path.
- The SDK passes the provided byte array through `GlassModelControl` without transformation.
- Confirmed app-side subcommands:
  - `[0x02, 0x01, 0x01]` -> photo
  - `[0x02, 0x01, 0x02]` -> video
  - `[0x02, 0x01, 0x04]` -> transfer mode / bring up Wi-Fi P2P and report IP
  - `[0x02, 0x01, 0x08]` -> audio
  - `[0x02, 0x01, 0x0B]` -> assistant stop
  - `[0x02, 0x01, 0x0F]` -> reset device P2P
  - `[0x02, 0x04]` -> media counts query
- Strong implication:
  - `0x02` is an operation family selector
  - `0x01` appears to be a mode/action selector namespace
  - the third byte selects the concrete work mode or control action
  - `[0x02, 0x04]` is a shorter query form for media enumeration

## Confirmed Response Parsing Offsets

- battery:
  - `data[6]` = battery
  - `data[7] == 1` = charging
- classic Bluetooth:
  - `data[6..11]` = MAC
  - `data[12]` = name length
  - `data[13..]` = BT name
- device info:
  - `data[7..8]` = firmware string length
  - `data[9..10]` = hardware string length
  - `data[11..12]` = Wi-Fi firmware string length
  - `data[13..14]` = Wi-Fi hardware string length
  - strings begin at `data[15]`
- glasses control:
  - `data[7]` = data type
  - if `dataType == 4`:
    - counts at `8..13`
  - if `dataType == 3`:
    - P2P IP derived from bytes `10..13`

## Likely Mode Values

- `photo=0x01`
- `video=0x02`
- `videoStop=0x03`
- `transfer=0x04`
- `ota=0x05`
- `aiPhoto=0x06`
- `speechRecognition=0x07`
- `audio=0x08`

## Open Questions

- which operations use `6e40...` versus `de5b...`
- exact payload bytes for battery command
- exact payload bytes for MAC command
- exact transfer mode command sequence
- notify frame structure
- checksum and length fields
- heartbeat cadence
- AI voice framing

## Working Assumptions

- No usable Java decompiler is installed locally on YeOldeBot right now.
- The extracted AAR constants are more trustworthy than generic BLE/NUS examples from the web.
- Until decompilation succeeds, class-string extraction remains the current source of truth for Android SDK internals.

## External Corroboration

- The strongest public non-HeyCyan protocol match is the OUDMON-family "Big Data" documentation at:
  - `https://colmi.puxtril.com/bigdata/`
- It corroborates:
  - the `de5bf728... / de5bf729... / de5bf72a...` UUID family
  - the `0xBC + cmd + len + CRC16 + payload` envelope
- Best public HeyCyan-specific repos are still:
  - `ebowwa/HeyCyanSmartGlassesSDK`
  - `FerSaiyan/Alternative-HeyCyan-App-and-SDK`
  - `DineshKumarCLG/vision-app`
- Broad web and Mandarin searches have not produced a better upstream SDK or cleaner OEM drop than those sources.

## Design Implications

- Treat `HeyCyan` as a brand layer, not the most authoritative technical source.
- Treat the decompiled Android AAR as the primary protocol source of truth.
- Treat external OUDMON-family docs as corroboration, not replacement.
- Prefer designing modifications around the big-data path first:
  - `de5b...` service family
  - `0xBC` envelope
  - explicit command IDs and response parsers
- Keep the architecture provider-agnostic on the AI side:
  - glasses transport
  - protocol/parser layer
  - model-provider adapter
  - response/playback layer
- Modification entry points are now clearer:
  - work-mode control via `glassesControl`
  - media import via transfer mode plus `media.config`
  - AI/session control via `68`, `69`, `72`, and `89`

## Capture Template

Use this exact format:

```text
Action:
Write UUID/handle:
Write hex:
Notify UUID/handle:
Notify hex:
Timestamp / ordering notes:
```

If multiple notify packets occur, list them in order.


## 2026-03-15: Android Extraction Findings

### What changed

- extracted numeric Android command IDs directly from `Constants.class`
- confirmed the old-protocol request frame builder shape from `BaseReqCmd`
- recovered the battery response field offsets from `BatteryResponse.acceptData`
- recovered constructor payload layouts for `AppRevisionReq` and `GlassModelControlReq`

### Evidence

- `CMD_GET_DEVICE_ELECTRICITY_VALUE = 0x03`
- `CMD_MSG_GET_HW_AND_FW_VERSION = 0x93` (signed byte `-109`)
- `CMD_DEVICE_GLASS_MODEL_CONTROL = 0x3E`
- `BaseReqCmd.getData()` allocates `CMD_DATA_LENGTH`, writes command key at byte `0`, copies `subData` starting at byte `1`, then calls `addCRC(...)`
- `BatteryResponse.acceptData([B)` stores the full response as `subData`, reads battery from byte index `6`, and treats byte index `7 == 0x01` as `charging = true`
- `AppRevisionReq(int)` calls the superclass with command key `0xA1` and uses one-byte `subData = [arg0]`
- `GlassModelControlReq(int, int)` calls the superclass with command key `0x3E` and uses `subData = [0x02, arg0, arg1]`

### Implications

- the Android protocol family in the AAR is not just symbolic; we now have concrete command IDs for battery, version, and glass-model control
- battery response parsing depends on bytes `6` and `7` of the parser input, so any capture El returns should preserve full notify bytes, not shortened payload guesses
- `glassModelControl` likely carries an operation selector byte `0x02` followed by two mode/control bytes


## 2026-03-15: Response Layout Findings

### What changed

- extracted request-frame length and checksum placement from `BaseReqCmd`
- extracted `DeviceInfoResponse` field layout
- extracted both `GlassModelControlResponse` (bigData path) and `GlassModelControlResp` (older path)

### Evidence

- `CMD_DATA_LENGTH = 16`
- `BaseReqCmd.addCRC([B)` iterates over bytes `0..14` and writes a derived checksum byte into byte `15`
- `DeviceInfoResponse.acceptData([B)` reads four 2-byte lengths from byte ranges `7:9`, `9:11`, `11:13`, `13:15`, then decodes four UTF-8 strings starting at byte `15`:
  - firmwareVersion
  - hardwareVersion
  - wifiFirmwareVersion
  - wifiHardwareVersion
- `GlassModelControlResponse.acceptData([B)` uses `dataType = byte[7]`
  - `dataType == 1`: `glassWorkType = byte[8]`; for work types `1,2,4,6,7,8,11,12,18`, `errorCode = byte[9]`, and when `errorCode == 0`, `workTypeIng = byte[10]`
  - `dataType == 2`: `videoAngle = byte[8]`, `videoDuration = bytes[9:11]`
  - `dataType == 3`: parses a dotted `p2pIp` string from bytes `10..13` via `ByteUtil.byteToInt(...)`
  - `dataType == 4`: `imageCount = bytes[8:10]`, `videoCount = bytes[10:12]`, `recordCount = bytes[12:14]`
  - `dataType == 6`: `recordAudioDuration = bytes[9:11]`
- older `GlassModelControlResp.acceptData([B)` uses `dataType = byte[1]`
  - `dataType == 1`: `glassWorkType = byte[2]` and formats `wifiMac` from bytes `4..9`
  - `dataType == 4`: `imageCount = bytes[2:4]`, `videoCount = bytes[4:6]`

### Implications

- version/info responses in the newer parser are length-prefixed string bundles, not fixed-position ASCII fragments
- glass-model-control is carrying stateful work-mode responses, transfer/media counters, and likely Wi-Fi/P2P readiness information
- the older response path explicitly formats a six-byte MAC from the response body, which means MAC-related behavior may be encoded through glass-model-control response families, not only a standalone MAC getter
- transfer-mode captures from El are especially important because `dataType == 3` and `dataType == 4` appear directly tied to P2P IP readiness and media counts


## 2026-03-15: Big-Data Command Mapping

### What changed

- extracted `LargeDataHandler` method bodies for the key glasses features
- recovered big-data command types for battery, device info, control, heartbeat, OTA URL, AI voice, wear check, and thumbnails
- recovered the big-data header layout and byte order
- recovered concrete `glassesControl(...)` payloads from the Android demo app

### Evidence

- `LargeDataHandler.addHeader(int, byte[])` builds a frame as:
  - byte `0`: `0xBC`
  - byte `1`: big-data command type
  - bytes `2..3`: payload length from `DataTransferUtils.shortToBytes(...)`
  - bytes `4..5`: CRC16 of payload from `DataTransferUtils.shortToBytes(...)`
  - bytes `6+`: payload bytes
- `DataTransferUtils.shortToBytes(S)` stores low byte first and high byte second.
  Inference: the big-data header length and CRC fields are little-endian.
- recovered big-data command types from `LargeDataHandler`:
  - `glassesControl` -> `0x41`
  - `syncBattery` -> `0x42`
  - `syncDeviceInfo` -> `0x43`
  - `aiVoiceWake` -> `0x44`
  - `syncHeartBeat` -> `0x45`
  - `wearCheck` -> `0x46`
  - `aiVoicePlay` -> `0x48`
  - `writeIpToSoc` -> `0xFC`
  - `syncPictureThumbnails` / `getPictureThumbnails` -> `0xFD`
- recovered payload shapes from `LargeDataHandler` and bean classes:
  - `syncBattery()` sends big-data cmd `0x42` with empty payload (`byte[2]` placeholder in code before headering)
  - `syncDeviceInfo(...)` sends big-data cmd `0x43` with empty payload (`byte[2]` placeholder)
  - `syncHeartBeat(x)` sends big-data cmd `0x45` with payload `[x, 0x01]`
  - `writeIpToSoc(url, ...)` sends big-data cmd `0xFC` with payload built by `WifiInfoReq(url)` = `[0x02, urlLen, <UTF-8 url bytes>]`
  - `aiVoiceWake(enableQuery, enableFlag, ...)` sends big-data cmd `0x44`
    - if first bool is true: payload `[0x02, enableFlag ? 0x01 : 0x00]`
    - else: payload `[0x01, 0x00]`
  - `aiVoicePlay(n, ...)` sends big-data cmd `0x48` with payload `[0x02, n]`
  - `wearCheck(enableQuery, enableFlag, ...)` sends big-data cmd `0x46`
    - if first bool is true: payload `[0x02, enableFlag ? 0x01 : 0x00]`
    - else: payload `[0x01, 0x00]`
  - `syncPictureThumbnails(index)` sends big-data cmd `0xFD` with payload `[0x01, lowByte(index), highByte(index)]`
- recovered concrete `glassesControl` call sites from `android/CyanBridge/MainActivity.kt`:
  - transfer mode request: `byteArrayOf(0x02, 0x01, 0x04)`
  - media count request: `byteArrayOf(0x02, 0x04)`
  - stop proprietary AI mode before assistant handoff: `byteArrayOf(0x02, 0x01, 0x0B)`
  - video start/stop wrapper uses `byteArrayOf(0x02, 0x01, 0x02)` and `byteArrayOf(0x02, 0x01, 0x03)`
  - audio start/stop wrapper uses `byteArrayOf(0x02, 0x01, 0x08)` and `byteArrayOf(0x02, 0x01, 0x0C)`
- project Android notes in `Alternative-HeyCyan-App-and-SDK/android/AGENTS.md` also document:
  - transfer mode over BLE: `glassesControl(byteArrayOf(0x02, 0x01, 0x04))`
  - P2P IP notify pattern: `loadData[6] == 0x08`
  - noisy P2P error notify pattern: `loadData[6] == 0x09`, often with `loadData[7] == 0xFF`

### Implications

- El's full notify captures should line up against a big-data framing model with a 6-byte prefix before payload content
- the transfer-mode trigger bytes are now concrete on the Android side: `[0x02, 0x01, 0x04]`
- media counts are likely requested via `glassesControl` rather than a separate dedicated command: `[0x02, 0x04]`
- OTA pull mode uses a distinct big-data command `0xFC` with a URL-bearing payload, separate from the glass-mode control family
- heartbeat and AI voice flows are also in the same big-data envelope, so future captures should preserve the `0xBC` frame prefix if visible at the logging layer

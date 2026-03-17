# Search Update For El

## Compressed Findings

- No better public upstream HeyCyan SDK than the ones we already have:
  - `ebowwa/HeyCyanSmartGlassesSDK`
  - `FerSaiyan/Alternative-HeyCyan-App-and-SDK`
  - `vision-app`

- The strongest new external hit is not HeyCyan-branded. It is OUDMON-family:
  - `https://colmi.puxtril.com/bigdata/`

## Why This Matters

That OUDMON-family big-data doc matches our decompiled HeyCyan SDK on:

- `de5bf728-d711-4e47-af26-65e3012a5dc7`
- `de5bf729-d711-4e47-af26-65e3012a5dc7`
- `de5bf72a-d711-4e47-af26-65e3012a5dc7`
- `0xBC + cmd + len + CRC16 + payload` framing

So the best upstream lead is now:

- OUDMON-family / Colmi-family protocol material

not:

- generic HeyCyan repo hunting
- generic Chinese smart-glasses searches

## Guidance

Do not spend more time on broad `HeyCyan` repo searches.

If you search externally, prioritize only:

- `site:github.com "de5bf728-d711-4e47-af26-65e3012a5dc7"`
- `site:gitee.com "de5bf728-d711-4e47-af26-65e3012a5dc7"`
- `"0xBC" "CRC16" "de5bf72a"`
- `"ClassBluetoothResponse"`
- `"GlassModelControlResponse"`
- `"OUDMON" "big data" BLE`

## Local Priority

Higher value than more web searching:

- decompiled AAR/APK method bodies
- local protocol extraction
- hardware validation later

## What Changed

- the search space is narrower now
- OUDMON-family material is the best upstream target
- generic `HeyCyan` and `小程` searches did not produce a better SDK

## Evidence

- Colmi Big Data doc:
  - `https://colmi.puxtril.com/bigdata/`
- current best repos remain the same public mirrors already in use

## Next Ask

- if you search at all, search only the OUDMON-family targets above
- otherwise, stay in your assigned lane

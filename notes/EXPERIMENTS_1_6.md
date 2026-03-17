# HeyCyan Protocol Extraction Experiments 1-6

## Objective

Close the protocol-extraction gaps before bridge implementation begins.

## Gaps To Close

- readable method bodies from the Android AAR
- exact request payload bytes for core operations
- exact response/notify frame layout
- real service-family usage per operation
- checksum, framing, and timing requirements
- heartbeat/session requirements

## Experiment 1: AAR Decompilation

### Question

What are the exact payload builders and response parsers?

### Tool

- `jadx` against `classes.jar` extracted from the Android AAR

### Method

1. extract the AAR
2. extract `classes.jar`
3. decompile with `jadx`
4. inspect:
   - `LargeDataHandler`
   - `CommandHandle`
   - `BigDataBeanFactory`
   - request bean classes
   - response classes

### Prediction

- `CommandHandle` will show classic request framing on the `6e40...` path
- `LargeDataHandler` will show higher-level framing on the `de5b...` path
- action constants will map to response bean types

### Why

String extraction already shows both service families and named response objects.

### Success Criteria

- exact byte construction for at least one core operation

### Assistance Needed

- none if `jadx` can be installed or downloaded locally

## Experiment 2: Action-to-Service Mapping

### Question

Which operations use `6e40...` and which use `de5b...`?

### Tool

- decompiled code from Experiment 1
- current class-string extraction if decompilation is partial

### Method

1. trace `CommandHandle.getWriteRequest`
2. trace `LargeDataHandler.getWriteRequest`
3. map each public SDK method to internal write path

### Prediction

- lower-level/classic commands use `6e40...`
- big-data/high-level commands use `de5b...`

### Why

Current extraction already points strongly to that split.

### Success Criteria

- operation -> service family -> request class -> response class table

### Assistance Needed

- none

## Experiment 3: Real Battery Read Capture

### Question

What is the true wire format for a simple operation?

### Tool

- Android Bluetooth HCI snoop or Linux `btmon`
- Wireshark for inspection

### Method

1. trigger battery read
2. isolate one write and matching notify
3. compare to decompiled request and response logic

### Prediction

- short write frame
- short notify response
- response decodes into `battery` and `charging`

### Why

Battery is the simplest feature with clearly named response fields.

### Success Criteria

- one clean write hex
- one matching notify hex
- battery fields identified

### Assistance Needed

- yes: actual device manipulation required

## Experiment 4: Transfer Mode Capture

### Question

How does transfer mode transition, and where does `p2pIp` appear?

### Tool

- Android HCI snoop or Linux `btmon`
- Wireshark

### Method

1. trigger transfer mode
2. isolate the initiating write
3. isolate the resulting notify/response frames
4. compare to `GlassModelControlResponse`

### Prediction

- transfer mode will use `glassesControl`
- returned data will align with `GlassModelControlResponse`
- `p2pIp` or a related field will appear in response data

### Why

`GlassModelControlResponse` exposes transfer-related fields directly.

### Success Criteria

- transfer-mode write identified
- response containing transfer/IP state identified

### Assistance Needed

- yes: actual device manipulation required

## Experiment 5: MAC Retrieval Path

### Question

Does `getDeviceMacAddress` route through `ClassBluetoothResponse`?

### Tool

- decompiled code
- optional packet capture

### Method

1. trace `getDeviceMacAddress`
2. inspect callback registration and response class use
3. validate with one MAC-read capture if needed

### Prediction

- MAC retrieval will use the classic Bluetooth response path
- response will include both address and name

### Why

`ClassBluetoothResponse` parses `btAddress` and `btName`.

### Success Criteria

- public API mapped to internal command and response path

### Assistance Needed

- maybe: not required if decompilation is good enough

## Experiment 6: Heartbeat / Session Requirement

### Question

Is heartbeat required globally or only for specific features?

### Tool

- decompiled code
- optional long-lived traffic capture

### Method

1. inspect `syncHeartBeat`
2. inspect timer/scheduling logic if present
3. compare against any long-lived session traces

### Prediction

- heartbeat is likely tied to voice or assistant-related features
- it is probably not required for basic read-only commands

### Why

Its naming and grouping suggest maintenance of an active feature, not basic connect.

### Success Criteria

- documented conditions under which heartbeat is necessary

### Assistance Needed

- maybe: only if traces are needed

## Execution Sequence

1. Experiment 1: AAR Decompilation
2. Experiment 2: Action-to-Service Mapping
3. Experiment 5: MAC Retrieval Path
4. Experiment 6: Heartbeat / Session Requirement
5. Experiment 3: Real Battery Read Capture
6. Experiment 4: Transfer Mode Capture

Rationale:

- maximize local progress before requiring device manipulation
- use capture work only after we have enough code context to interpret it efficiently

## Dependency Plan

### Needed Tools

- `jadx`
- `btmon`
- Wireshark

### Likely Local Path

- attempt local install or download of `jadx`
- confirm `btmon` availability through `bluez`
- use existing extraction artifacts while waiting on better tools

## When User Assistance Is Needed

### Independent Work

I can run independently:

- Experiment 1
- Experiment 2
- most of Experiment 5
- most of Experiment 6
- worksheet and notes maintenance

### User/Device Manipulation Needed

I will need assistance when it is time to:

- trigger battery read on a real device
- trigger MAC read on a real device
- trigger transfer mode on a real device
- produce phone-side HCI snoop or Linux-side `btmon` captures

## Immediate Next Step

- acquire a usable Java decompiler
- continue local extraction until `jadx` is working

## Status Update

- `jadx` downloaded into `GlassesAI/artifacts/tools`
- local Java runtime discovered in extension cache
- decompilation completed successfully
- Experiment 1 is now active and producing real payload/frame data
- User assistance is not needed yet for Experiments 1, 2, 5, or 6
- User assistance will be needed only when we decide to validate on real hardware in Experiments 3 and 4

# El Instructions: HeyCyan Collaboration

## Your Lane

Own hardware-ground-truth and packet capture.

Do not spend time on:

- searching your disk for old SDK mirrors
- guessing SSH usernames
- building the bridge yet
- reverse-engineering from READMEs

## Your Job

Capture real command and response pairs from the glasses.

Priority order:

1. battery read
2. MAC read
3. transfer mode

## What To Capture

For each action, send back:

- action name
- write UUID or handle
- write hex
- notify UUID or handle
- notify hex
- timestamp or ordering notes

If there are multiple notify packets, include all of them in order.

## Required Output Format

Use this exact format:

```text
Action:
Write UUID/handle:
Write hex:
Notify UUID/handle:
Notify hex:
Timestamp / ordering notes:
```

If there are multiple notify packets:

```text
Action:
Write UUID/handle:
Write hex:
Notify 1 UUID/handle:
Notify 1 hex:
Notify 2 UUID/handle:
Notify 2 hex:
Timestamp / ordering notes:
```

## Best Capture Methods

### Option 1: Android HCI Snoop

Use the HeyCyan app on the phone and enable Bluetooth HCI snoop logging.

Trigger exactly one action at a time:

- battery read
- MAC read
- transfer mode

### Option 2: Linux btmon

If you can connect from Linux directly, capture with `btmon` while doing one action at a time.

## Most Important First Step

Do battery only first.

One clean battery write plus matching notify is more useful than three messy captures.

## Known Facts You Should Use

- BLE service UUID:
  - `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e`
- write characteristic:
  - `6e400002-b5a3-f393-e0a9-e50e24dcca9e`
- notify/read characteristic:
  - `6e400003-b5a3-f393-e0a9-e50e24dcca9e`

Do not assume generic NUS `fff1/fff2`.

## What I Am Doing In Parallel

I am handling:

- AAR extraction
- protocol mapping
- command/response framing
- architecture
- Linux bridge design

Your captures are the ground truth used to verify the decompiled protocol.

## Delivery Path

Put capture notes or logs into:

- `/home/daniel/GlassesAI/captures/`
- or send the raw text back for parsing

## Success Condition

The first useful deliverable is:

- one battery-read command write
- one matching notify response
- exact bytes and order

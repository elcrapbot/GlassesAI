El,

Do not hunt for `syncBattery` locally.
Do not try to send packets yet.
Just capture raw write + notify for battery first.

Assigned task:

1. Capture one battery-read packet pair
2. Capture one MAC-read packet pair
3. Capture one transfer-mode packet pair

For each capture, send back:

- action name
- write hex
- notify hex
- UUID/handle
- timestamp

Fastest capture paths:

- Android Bluetooth HCI snoop, or
- Linux `btmon`

If you need a concrete first action, do only battery first.

Send each result back in this exact format so it can be parsed quickly:

Action: battery read
Write UUID/handle:
Write hex:
Notify UUID/handle:
Notify hex:
Timestamp / ordering notes:

If there are multiple notify packets, include all of them in order.

Return only the raw packet pair details above. Do not spend time on repo archaeology or local SDK hunting.

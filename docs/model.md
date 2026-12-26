# Model and trace guide

## Follow one packet

1. Config.data in engine.py returns UTF-8 text bytes or a generated A-to-Z byte pattern. Simulation splits them into ordered parts.
2. Sockets maps two logical processes to two destinations. A separate Chat probe tests isolation. Its bytes stay outside the experiment.
3. Simulation.run emits the opening events. fill sends as many segments as the current window allows. schedule uses a heap ordered by virtual time, then by insertion number.
4. send builds headers and checksums, arms timers when appropriate, decides whether the channel drops the segment and schedules arrival.
5. arrive verifies payload integrity. It delivers, buffers, discards or acknowledges according to the chosen protocol. give writes bytes into the destination mailbox.
6. feedback models the return path. on_feedback slides the sender window. expire ignores obsolete timer tokens and retries the appropriate range.
7. Simulation.run compares the final byte strings and records elapsed time, data losses, ACK losses, retries, peak window and goodput. This is local simulation, with no real sockets or packet capture.
8. Lab in gui.py renders the trace and settings. team.py exports PDF notes for the sender, channel and receiver. tests.py checks the engine and edge cases.

## Trace fields

The display counts packets from 1. The raw event field i starts at 0 and uses -1 for non-packet events. t is virtual time in milliseconds. base is the first unconfirmed index and next is the first unsent index. expected is the next receiver index in ordered modes. buf lists buffered indexes. acked contains selective confirmations above the base. A trace row captures state at the event, so the following event can show the resulting pointer update.

cwnd and rwnd are in segment slots. win is the TCP header window in bytes. seq and ack are wire values for the selected model. A dash means the protocol has no such field. A timer, when present, is an absolute virtual deadline. The display calls payload throughput goodput because it excludes headers and repeated bytes.

## Model boundaries

The sender sends a whole permitted burst at one virtual instant. UDP and RDT 1.0 are paced 3 ms apart. The link drops a data attempt if all one-way slots are occupied. The feedback path has a fixed delay, optional damage and loss, but no capacity limit. A one-time ACK fault refers to the data packet that caused the feedback. Probability draws are seeded per packet, attempt and fault class. A timeout scheduled at the same instant as an ACK is handled in insertion order.

RDT 2.0 retries an unreadable ACK to demonstrate ambiguity. RDT 2.1, 2.2 and 3.0 carry one-bit sequences while the model retains absolute indexes to track outstanding work. The GBN and SR examples use unbounded sequence numbers. TCP data uses byte sequence numbers, cumulative acknowledgements, simplified slow start and timeout recovery. Handshake and close are idealized. An ordinary clean link, a stalled sender and an incorrect payload are distinct outcomes.

## Reproducibility and limits

The generator uses the supplied seed. A transfer can contain at most 128 segments.
Every segment has a budget of 25 attempts and the engine stops after 20,000 events.
Already queued arrivals and feedback can still complete a transfer after the retry limit.

A saved version 3 project contains the configuration and playback position.
The simulator validates the settings and rebuilds the trace on load. Project files
over 32 MiB are rejected. Recent history stores up to six configurations under
`%LOCALAPPDATA%/NetSimPro3/recent.json` on Windows or `~/NetSimPro3/recent.json`
when LOCALAPPDATA is unset.

## Reading a comparison

The five protocols reuse the same input settings. Some settings apply only to
certain protocols. UDP has no ACK path, so dropping an ACK does not change its result.
Check the final payload before comparing elapsed times. A stalled sender, a missing
segment and a duplicate payload describe different failure modes.

The green bars in Compare measure the selected metric. Purple lines show the
reference scenario using the current data and ports. Changing playback speed
affects the animation only.

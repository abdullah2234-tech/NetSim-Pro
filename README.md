# NetSim Pro 3

What happens to packet 4 when packet 3 goes missing? Step through the transfer and watch the receiver decide whether to keep the data or discard it.

NetSim Pro is an offline transport-layer lab for students and instructors. It runs nine protocol models on a virtual clock. You can replay the same fault, inspect individual acknowledgements and compare how much work each sender does to recover.

![Selective Repeat holds packet 4 in the receive buffer while it waits for packet 3](docs/images/buffer.png)

## Try it in a terminal

Use Python 3.12 from the repository root. The comparison tool only uses the standard library.

```sh
python compare.py
python compare.py --scenario "Slow receiver"
python compare.py --project examples/lost-packet.json --json
```

The first command drops packet 3 once in a 960-byte transfer with twelve 80-byte segments, a 40 ms one-way delay and a 125 ms timeout.

| Protocol | Received | Retries | Virtual time | Exact payload |
| --- | ---: | ---: | ---: | --- |
| UDP | 11/12 | 0 | 73 ms | No |
| RDT 3.0 | 12/12 | 1 | 1,085 ms | Yes |
| Go-Back-N | 12/12 | 5 | 365 ms | Yes |
| Selective Repeat | 12/12 | 1 | 285 ms | Yes |
| TCP | 12/12 | 1 | 885 ms | Yes |

UDP finishes first but leaves a gap. Among the complete transfers, Selective Repeat finishes first because it keeps later packets and resends only the missing one. These times describe this simulation. Changing the window, timeout or fault can change the ranking.

## Run the desktop lab

Use 64-bit Python 3.12. On Windows, open PowerShell in this folder.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

On Linux or macOS with Python 3.12 and a graphical desktop, use the following commands.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python start.py
```

Dependencies are needed for installation. Once installed, the simulator runs locally and sends no network traffic.

## Follow the missing packet

1. Open **Simulator**. Choose **Selective Repeat** and **Lost packet**. Leave the message blank for the generated payload.
2. Open **Windows** and step until packet 4 enters the buffer. The receiver still expects packet 3.
3. Select **Finish** and check **Payload** for an exact byte match.
4. Open **Compare** and select **Lost packet**. Switch the metric to retries, then select the Go-Back-N row to replay its recovery.
5. Change the sender window to one in **Settings**. Predict the retry counts before selecting **Compare my settings**.

![Comparison screen with UDP incomplete and four complete transfers](docs/images/compare.png)

## Explore further

- **Simulator** includes UDP, RDT 1.0, 2.0, 2.1, 2.2 and 3.0, Go-Back-N, Selective Repeat and simplified TCP.
- **Sockets** shows how simulated ports and connection identifiers route data to two separate applications.
- **Live demo** includes 14 guided topics. Use F11 for full screen or open **NS → Keyboard shortcuts**.
- **File → Open project** loads [a five-packet text example](examples/lost-packet.json). It uses a smaller payload than the table above.
- **Export** saves CSV event logs, JSON runs, PNG views and PDF lab notes.

**Privacy.** Recent experiments and saved projects can contain typed messages. Use sample text, inspect exports before sharing and use **File → Clear recent experiments** to clear local history. Saved files remain on disk.

Read the [model and trace guide](docs/model.md), [test and build guide](CONTRIBUTING.md) or [third-party notices](NOTICE.txt).

## Credits and license

NetSim Pro began as a team project for a university computer networks course. This edition replaces personal student records with lab roles.

The project code is covered by the [MIT license](LICENSE). Third-party dependencies retain their own licenses.

# What we tested

[Home](../README.md) · [Sample notes](example.md) · [Privacy](privacy.md)

## Reproduce the hardware-free checks

```sh
python3 -B -m unittest discover -s tests -v
```

Tests create temporary synthetic records. They exercise the unpaired Mac bridge, argument checks, time limits, access control, template versioning, a notes-only sender and receiver, interrupted transfers, repeated acknowledgments and tamper detection. Local subprocess pipes stand in for SSH. No test records sound.

On macOS the application includes a separate self-test.

```sh
python3 everrec.py build
"build/EverRec 24.app/Contents/MacOS/EverRec24" --self-test
```

This opens a hidden WebKit view, loads the sample library and exits. It does not contact a Pocket. The app is locally signed. There is no notarized installer.

## Prior Pocket 128S run

The following measurements come from the 1.4.1 engine on a configured Pocket. It ran in a separate working directory with synthetic English audio while the real microphone stayed paused. The public setup script and new SSH alias handling were added afterward. A fresh hardware installation of this distribution remains unverified.

| Check | Observation |
| --- | --- |
| Segmentation | All 37 replay cases matched the saved boundaries. None of the 17 negative samples started a recording. |
| Continuous input | One 287.17-second stream yielded two meetings. A four-second pause stayed in the first meeting. A 26-second gap separated the two. |
| English transcription | Across 601 reference words there were nine word edits after removing punctuation and case, with differences in number formatting retained. |
| Notes | Two English summaries, nine decision entries and six action items. Some decisions overlap. |
| Local memory | Two approved meetings produced 17 index entries. The budget question returned $1,200 and the separate travel rule. A question about a satellite contract returned insufficient evidence. Removing access to one meeting left one eligible meeting. |
| SSH transfer | Interrupted a notes transfer after 160 bytes, resumed it and verified both receipts. A repeated pull transferred zero duplicate bytes. |

| Synthetic input | ASR call | Notes call |
| --- | ---: | ---: |
| Office pilot, six turns repeated once | 36.47 s | 14.78 s |
| Customer workshop, ten turns | 26.16 s | 15.77 s |

The numbers are individual model calls, excluding recording, silence detection, queuing and transfer. Speaker labels are anonymous. These samples do not establish performance in a noisy room or with overlapping speakers. The tests did not include a 24-hour endurance run or a physical network disconnection.

## Code map

| Entry | Responsibility |
| --- | --- |
| [everrec.py](../everrec.py) | Build the app, check packages, pair and manage sync |
| [device.py](../src/device.py) · [live.py](../src/live.py) · [panel.py](../src/panel.py) | Device services, recording windows and indicator |
| [listen.py](../src/listen.py) · [worker.py](../src/worker.py) · [minutes.py](../src/minutes.py) | Speech boundaries, jobs and structured notes |
| [inference.py](../src/inference.py) · [semantic.py](../src/semantic.py) | Local model adapters |
| [privacy.py](../src/privacy.py) · [outbox.py](../src/outbox.py) · [sync.py](../src/sync.py) | Permission, export and pull |
| [memory_index.py](../src/memory_index.py) · [vault.py](../src/vault.py) | Search and evidence selection |
| [demo.html](../demo.html) · [Studio.swift](../src/Studio.swift) · [studio.py](../src/studio.py) | Shared UI, native wrapper and local bridge |

To propose another model, test its timestamps, response shape and evidence handling with synthetic input first. The current adapter accepts only its named local models.

# What we tested

[Home](../README.md) · [Sample notes](example.md) · [Comparisons](#earlier-comparisons) · [Privacy](privacy.md)

## Reproduce the hardware-free checks

```sh
python3 -B -m unittest discover -s tests -v
```

Tests create temporary synthetic records. They exercise the unpaired Mac bridge, argument checks, time limits, access control, template versioning, a notes-only sender and receiver, interrupted transfers, repeated acknowledgments and tamper detection. Local subprocess pipes stand in for SSH. No test records sound.

[Meeting edit tests](../tests/test_boundaries.py) simulate model replies and reject network and process calls inside each fixture. They check confirmation, time windows, citations, undo, paging, permissions and concurrent edits. The index test uses synthetic vectors when NumPy is available. These checks do not measure the model's judgment on real conversations.

On macOS the application includes a separate self-test.

```sh
python3 everrec.py build
"build/EverRec 24.app/Contents/MacOS/EverRec24" --self-test
```

This opens a hidden WebKit view, loads the sample library and checks merge, undo and split before exiting. It does not contact a Pocket. The app is locally signed. There is no notarized installer.

## Multiple speakers and interruptions

[Read the speaker study](speaker-tests.md) or [download the per-clip results](speaker-results.csv). The comparison uses the same 104 English files on two local ASR models and a second, 12-file script on Qwen. It separates word errors, anonymous grouping, assignment errors and timestamps that deserve a second listen.

[Offline regression tests](../tests/test_speakers.py) cover fallbacks, local model selection, citation checks, mixed voices, edited timestamps and review prompts. The feature tests can use NumPy when available. They require neither a microphone nor a model service.

## Meeting edits on Pocket

Three synthetic English clips (76.5 seconds total) went through Qwen3-ASR-1.7B and Qwen4-35B-A3B on a Tiiny Pocket. The Mac editor used an isolated library. Recording stayed paused. Only local model endpoints were available. One transcription request returned HTTP 500 on a rerun and succeeded on retry.

| Case | What happened |
| --- | --- |
| [Room booking after a break](https://triskn.github.io/everrec-24/#boundaries) | With a simulated two-minute gap, Pocket suggested merging the search for 80 seats with the decision to book Hall B (90 seats) in 0.697 s. |
| Different subjects close together | Pocket recommended keeping the booking and payroll separate despite a shorter 75-second gap (0.702 s). Both suggestions required confirmation to change the library. |
| [Payroll followed by warehouse safety](https://triskn.github.io/everrec-24/#split) | The test selected the speech timestamp at 19.177 s for a scripted change at 19.160 s. Nina’s spreadsheet stayed under payroll and Omar’s replacement ramp under safety. A person picks the cut in the editor. |

The library went from three meetings to two after a merge, back to three after a split, then to two and three as we undid both edits. The original files matched their initial checksums. The screenshots show the English browser demo replaying the two saved Pocket results. You can try each edit separately.

In a separate check with **18 scripted pairs of notes**, the local model handled 13 pairs (eight merge suggestions, five keep separate). Its median response time on Pocket was **0.703 s**, excluding SSH and human review. Explicit closing and opening cues kept three pairs separate. Time rules excluded one overlap and one gap over ten minutes.

An earlier run incorrectly suggested joining interviews with different candidates. We added the closing and opening rule, then reused some of those examples. All 18 final outcomes matched the expected labels. These are regression checks. Accuracy in a live meeting room remains unknown.

## Prior Pocket 128S run

These measurements came from an internal build on a configured Pocket before the public v0.1.0 release. It ran in a separate working directory with synthetic English audio while the real microphone stayed paused. The public setup script and new SSH alias handling were added afterward. A fresh hardware installation of this distribution remains unverified.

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

## Earlier comparisons

These experiments used synthetic speech, notes and background sounds. Each table describes a separate run. The deployment check above repeated the office conversation once. The prompt comparison below played it once. Neither test measures a full day of use.

### When a noise starts a meeting

On a Mac, we fed identical audio to an experimental set of sound detection rules and to Silero VAD 6.2.0. Lower counts are better. Each row counts a specific failure.

| Mac replay | Sound rules | Silero VAD |
| --- | ---: | ---: |
| False starts on 10 non-speech sounds | 6/10 | 0/10 |
| Unintended merges across 25-second gaps containing those sounds | 18/30 | 0/30 |
| Completely missed utterances at 0 dB signal-to-noise ratio | 15/16 | 0/16 |
| Unwanted starts on two-second snippets of speech | 2/3 | 3/3 |

The 30 gaps reused ten generated sounds across three pairs of utterances. Cycling fan noise, typing and a simulated printer were among the sounds that fooled the rules. In a separate continuous replay at 0 dB, Silero clipped the beginning of one utterance. Speech nearby can still start a recording. The [microphone controls](setup.md#record-your-first-meeting) matter even when detection works as designed.

### Two ways to write the notes

We reproduced the [Meetily v0.5.1 standard template](https://github.com/Zackriya-Solutions/meetily/blob/v0.5.1/frontend/src-tauri/templates/standard_meeting.json) and [final summary prompt](https://github.com/Zackriya-Solutions/meetily/blob/v0.5.1/frontend/src-tauri/src/summary/processor.rs#L228-L251) on the same Pocket 128S as the EverRec general template. Both used the same timestamped transcript per meeting, a loaded Qwen4-35B-A3B, temperature 0, thinking off and a 1,500-token output limit. We timed three model calls per combination, varying the order.

| Input | EverRec calls (s) | Meetily prompt calls (s) | Median seconds, EverRec / Meetily prompt | Median output tokens, same order |
| --- | --- | --- | --- | --- |
| Office pilot, 58.81 s | 7.6865, 8.3862, 8.1640 | 12.6597, 10.1145, 11.1629 | 8.16 / 11.16 | 346 / 405 |
| Workshop, 107.54 s | 11.4425, 11.1120, 12.3108 | 13.8556, 12.0696, 13.1624 | 11.44 / 13.16 | 457 / 557 |

EverRec requested shorter structured JSON. The Meetily prompt asked for Markdown with additional discussion points. Output length helps explain the difference. The full Meetily app was never run. These figures exclude transcription, queuing, silence detection and transfer.

For context, a separate early comparison used the same 287.17-second input on a single Pocket using the same ASR and notes models. Our [AllDayRec v0.4.0](https://github.com/suyiiyii/alldayrec/tree/v0.4.0) integration took 106.89 seconds in model calls across two meetings. The standalone EverRec prototype took 69.93 seconds. Both split the input into two meetings. The first workflow produced more fields and 1,666 output tokens for notes versus 593. We compared saved runs with different audio trims and uncontrolled load. These times describe those configurations only.

### Searching the notes

In a separate Mac test, we annotated acceptable passages in 56 entries from ten synthetic meetings. The [saved rankings](../src/retrieval_demo.json) let you check which passage appeared first. We rescored the English portion of the saved runs. The main set includes 12 exact queries and 12 paraphrases. The follow-up uses the same library with different questions. Each set also has three questions without an answer, excluded below. Each cell gives first-place hits followed by top-three hits on answerable queries.

| Question set | Keyword | Semantic | Hybrid |
| --- | ---: | ---: | ---: |
| Main, 24 questions | 13 / 16 | 17 / 20 | 17 / 21 |
| Follow-up, 12 questions | 6 / 9 | 7 / 8 | 7 / 11 |

Retrieval and answering are separate steps. On 20 additional questions, the evidence check withheld answers on all ten questions without support. It returned the expected passage on five of ten answerable questions and declined the other five.

For the scale test, we expanded ten synthetic meetings with 990 generated, repetitive records. With 5,006 entries already indexed, median hybrid retrieval took **144.17 ms** across 12 queries on a 16 GB M5 Mac using Qwen3-VL-Embedding-2B. Timing included embedding each question, access checks and reading the first matching note when available. It excluded startup, building the index, SSH, UI rendering and answer generation. The Pocket run above used two meetings.

## Code map

| Entry | Responsibility |
| --- | --- |
| [everrec.py](../everrec.py) | Build the app, check packages, pair and manage sync |
| [device.py](../src/device.py) · [live.py](../src/live.py) · [panel.py](../src/panel.py) | Device services, recording windows and indicator |
| [listen.py](../src/listen.py) · [worker.py](../src/worker.py) · [minutes.py](../src/minutes.py) | Speech boundaries, jobs and structured notes |
| [voice_groups.py](../src/voice_groups.py) · [note_checks.py](../src/note_checks.py) | Per-meeting voice labels, field checks and optional listening prompts |
| [inference.py](../src/inference.py) · [semantic.py](../src/semantic.py) | Local model adapters |
| [privacy.py](../src/privacy.py) · [outbox.py](../src/outbox.py) · [sync.py](../src/sync.py) | Permission, export and pull |
| [boundaries.py](../src/boundaries.py) | Local merge suggestions and reversible changes to the meeting library |
| [memory_index.py](../src/memory_index.py) · [vault.py](../src/vault.py) | Search and evidence selection |
| [demo.html](../demo.html) · [Studio.swift](../src/Studio.swift) · [studio.py](../src/studio.py) | Shared UI, native wrapper and local bridge |

To propose another model, test its timestamps, response shape and evidence handling with synthetic input first. The current adapter accepts only its named local models.

# Who spoke, who owns the task, and what got missed?

[Home](../README.md) · [Results for all 116 clips](speaker-results.csv) · [Try a disputed owner](https://triskn.github.io/everrec-24/#review) · [Try a missed line](https://triskn.github.io/everrec-24/#overlap)

A speaker label answers “was that the same voice again?” A task owner answers “who agreed to do the work?” Someone can say “Mark will order the badges” without being Mark. EverRec handles the two questions separately.

## What changed on Pocket

1. [Qwen3-ASR-1.7B](../src/inference.py) produces timed words. The [worker](../src/worker.py) keeps those words, timestamps and reference numbers. Qwen4-35B-A3B still sees the original rows when it writes notes.
2. [Local grouping](../src/voice_groups.py) looks for gaps over 300 ms between words. It compares pitch and frequency patterns across turns. It uses average-link clustering without a head count. It needs 4–60 usable turns of 0.9–12 seconds and repeated evidence for at least two groups. Otherwise the original labels stay. The reader shows V1, V2 and so on. Mixed rows can show Unknown. Only confident matches carry across adjacent blocks. A new meeting starts with no voice history.
3. [Field checks](../src/note_checks.py) compare the proposed owner and weekday with the cited lines. Unsupported fields are cleared. Selected currency expressions in actions and decisions get a warning if absent from the source. These are narrow English text checks. They cannot verify every date or amount.
4. If [MOSS is already running](setup.md#optional-second-transcript), [the notes worker](../src/minutes.py) checks blocks containing a cited task. It looks for an explicit assignment near the same time with a different name, at least two matching task words and a matching weekday if present. **Check owner** leaves the field blank. The app never promotes the other model's guess to the owner.
5. A second reading can also mention a task absent from the first. For an explicit assignment with a weekday and little matching text nearby or in the notes, **Check audio** gives a time to listen again. It shows up to six times. No secondary transcript is saved. No extra task enters search. [Flagged entries](../src/support.py) cannot serve as direct answers.

## How well did grouping work?

The score counts correctly transcribed words assigned to the right anonymous voice. We align words, then find the best one-to-one pairing of labels to reference voices separately for each clip. Unmatched words are excluded from this score. Word error rate (WER) counts substitutions, deletions and insertions against the script. Grouping cannot change WER.

| Multi-voice turns | Clips changed / tested | Correct labels before | Correct labels after | Exact voice count before → after |
| --- | ---: | ---: | ---: | ---: |
| Development rotations | 27 / 28 | 1,490 / 2,646 (56.31%) | 2,401 / 2,646 (90.74%) | 5 → 18 |
| Reserved rotations | 27 / 28 | 1,536 / 2,642 (58.14%) | 2,335 / 2,642 (88.38%) | 7 → 14 |
| Different script | 3 / 10 | 772 / 1,294 (59.66%) | 872 / 1,294 (67.39%) | 2 → 2 |

The first two sets share speech files with different voice assignments. The new script uses the same pool of eight synthetic voices. On five new dry clips the score moved from 48.77% to 61.88%. On five different mixes with simulated echoes and noise it moved from 70.59% to 72.91%. The mixes differ in more than noise. All ten one-voice controls across both scripts kept a single label.

### By number of voices

Each row pools eight rotations of the first script, including the development clips. Each clip has 95 reference words. The last column counts clips where the number of distinct labels equals the scripted number of voices.

| Voices | Qwen WER | Qwen labels | Regrouped labels | MOSS labels alone | Exact count, Qwen → regrouped |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.53% | 100% | 100% | 100% | 8 → 8 |
| 2 | 0.39% | 84.94% | 97.09% | 91.29% | 6 → 6 |
| 3 | 0.39% | 62.62% | 93.92% | 84.82% | 4 → 4 |
| 4 | 0.39% | 58.78% | 92.47% | 60.94% | 2 → 7 |
| 5 | 0.79% | 56.37% | 91.25% | 54.35% | 0 → 3 |
| 6 | 0.79% | 46.15% | 88.73% | 53.81% | 0 → 6 |
| 7 | 0.66% | 45.96% | 87.42% | 62.83% | 0 → 3 |
| 8 | 0.79% | 45.62% | 75.99% | 69.83% | 0 → 3 |

The scores are computed before word labels are displayed as rows. In a replay of all 116 files, the reader showed Unknown on nine mixed rows out of 1,419 total rows. Even when voices start together, the grouping rules can fire. This happened on two of 40 overlapping clips. We did not score voice identity during overlap.

## What happened when voices overlapped?

All six conditions use four voices in total. Each row covers eight clips, 288 distinct cue occurrences and 48 expected assignments. A cue counts if the target word appears anywhere. A complete assignment requires the correct owner, task keyword and weekday together in one action item. Additional incorrect tasks do not subtract from that count.

| Timing | Qwen cues | MOSS cues | Qwen complete | After optional checks | MOSS alone complete |
| --- | ---: | ---: | ---: | ---: | ---: |
| Taking turns | 287 | 234 | 48 | 48 | 32 |
| Next voice 0.5 s early | 273 | 219 | 40 | 39 | 27 |
| Next voice 1.0 s early | 262 | 90 | 30 | 30 | 9 |
| Two start together | 133 | 120 | 6 | 6 | 25 |
| Three start together | 40 | 77 | 0 | 0 | 5 |
| Four start together | 23 | 40 | 0 | 0 | 1 |

MOSS caught some tasks that Qwen missed in simultaneous speech. On clean turns across all eight voice counts, Qwen made 36 word edits in 6,080 words (0.59%) and MOSS made 941 (15.48%). Median ASR calls took 7.58 s and 12.54 s respectively. We kept Qwen for the primary transcript.

### The cost of withholding a name

| Across 48 four-voice clips | Complete / 288 | Wrong owner | Blank owner | Other action rows |
| --- | ---: | ---: | ---: | ---: |
| Original Qwen notes | 124 | 14 | 13 | 26 |
| Cited text checks | 124 | 13 | 14 | 26 |
| Cited text plus optional MOSS | 123 | 5 | 23 | 26 |

We count wrong and blank owners only where the task keyword and weekday already match. The other rows lack that pair and can include mistakes. The checks withheld nine wrong owners and one correct owner. **Five wrong owners remained.** [The demo](https://triskn.github.io/everrec-24/#review) shows the real Mike / Mark disagreement on synthetic audio. Only the demo displays both names.

### Did the time hints point to useful audio?

[At 00:09](https://triskn.github.io/everrec-24/#overlap), the main transcript kept the train to Denver. A simultaneous line about delivering samples disappeared. The extra check marked 9.12 seconds.

A useful hint had to land within half a second of the scripted task's start, with its object word missing from the primary transcript and the task / weekday pair absent from the notes. There were **29 hints across 13 clips**. Of these, 26 met the rule and three were unnecessary. Only 18 secondary lines also contained the correct name, object and weekday for a missing assignment. That is why the app offers listening times.

| Simultaneous starts | Missing task keywords | Useful hints |
| --- | ---: | ---: |
| Two voices | 34 | 19 |
| Three voices | 45 | 7 |
| Four voices | 48 | 0 |

The checks located **26 of 127** missing keywords. All three extra hints came from staggered starts. A meeting without a cited task can produce no hint at all. This is an exploratory result on the same examples used for design. A single mixed channel can lose both the words and the evidence that they were spoken.

## What ran where

- **Inputs.** 104 mono 16 kHz files (49 min 40 s) used eight macOS English voices, a 12-line script, normalized levels and eight rotations per condition. Regular turns or simultaneous groups had a 450 ms gap. Twelve new files (10 min 6 s) used sixteen new lines, shuffled turns, varied rate and gain, and 320–900 ms gaps. Half included simulated echoes and noise at 24 dB SNR. We fed files directly to Pocket. The microphone stayed paused.
- **Device.** Qwen3-ASR-1.7B and MOSS-Transcribe-Diarize ran separately on the same 104 inputs. We reused the original Qwen outputs after verifying the audio hashes. Both requests asked for English alignment and diarization. The runtimes reported different segmentation flags. Qwen4-35B-A3B used the General meeting template on both sets of 48 four-voice transcripts. The extra script tested Qwen and grouping only.
- **Verification.** The grouping code ran in memory on Pocket. Labels and fallback decisions matched the Mac on all 116 files. The median cost on the 56 original clips where grouping applied was 65 ms. Replaying the saved model responses through the app preserved text, source lines and timestamps. The optional check would call MOSS on 37 of 48 clips, with a median additional ASR call of 6.49 s on those clips. These are model timings, excluding loading, SSH and note generation.
- **Integration.** Three fresh in-memory runs used the device's existing credentials and local models. They reproduced the no-MOSS fallback, the blank badge owner with Tuesday retained and the 9.12 s hint. We fixed a test harness that had intercepted the outgoing WAV as well as its input. No service was installed and no live recording was made.
- **Rejected alternatives.** Weighting acoustic distances with MOSS labels scored 84.48% on the reserved rotations, below 88.38% for acoustic grouping alone. We also retried 84 short windows around cited names after gaps of at most 240 ms. Qwen found the expected name in only one of 11 wrong cases and lost it in 33 of 71 correct cases. Two windows lacked a scorable task and day. Neither approach ships.

These data cannot establish the best real room size, microphone range, identity accuracy, or performance on natural interruptions. For consequential decisions, repeat the assignment once with one person speaking.

## Check the numbers

[Each CSV row](speaker-results.csv) is one clip. Empty cells mean a metric was outside that test. For the reserved comparison, filter `subset=reserved` and `voices>1`. Divide the sums of `qwen_right` and `new_right` by the sum of `qwen_matched`. Use `new-dry` and `new-noise` together for the new script. Compare the label count with `voices` for the count score. `experimental_right` is the rejected MOSS-weighted variant.

`base`, `source`, `checked` and `moss` refer to primary notes, cited checks, optional dual checks and MOSS-only notes. Sum `markers`, `located` and `object_missing` for the listening test. `secondary_exact` requires all three fields in the secondary line. Retry columns count whether the expected name appeared anywhere in the short window. The file contains scores only.

Run `python3 -B -m unittest discover -s tests -v` for the offline behavior checks. They do not rerun the device benchmark. The raw audio and model responses are outside this public repository.

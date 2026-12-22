<p align="center">
  <img src="docs/images/everrec.svg" width="100%" alt="EverRec 24 — Local meeting notes for Tiiny Pocket and Mac">
</p>

<p align="center">
  <strong><a href="https://github.com/triskn/everrec-24/releases/download/v1.4.1-preview.1/EverRec-24-demo.zip">Offline demo (49 KB ZIP)</a></strong>
  &nbsp; · &nbsp; <a href="docs/setup.md">Set up a Pocket</a>
  &nbsp; · &nbsp; <a href="docs/guide.md">User guide</a>
  &nbsp; · &nbsp; <a href="docs/privacy.md">Data and privacy</a>
  &nbsp; · &nbsp; <a href="docs/testing.md">Test results</a>
</p>

**EverRec 24** turns a Tiiny Pocket into a meeting recorder. Pocket detects speech, separates meetings, transcribes conversations and writes notes locally. Your Mac can collect just the notes over SSH when it reconnects. Audio and transcripts can stay on the device.

**Which budget did we actually approve?** Three meetings mentioned three different numbers. Open the sample library, choose **Try a sample question** and ask **What was the Orchid launch budget?** Follow the decision from $8,000 to $12,000 to the final $9,500. Select any entry to read the source note.

[![English sample library showing three dated budget decisions and the final sign-off](docs/images/history.png)](docs/images/history.png)

## Try it in a minute

1. [Download the demo](https://github.com/triskn/everrec-24/releases/download/v1.4.1-preview.1/EverRec-24-demo.zip), unzip it and double-click **EverRec 24.html**. You can also [inspect the source](demo.html).
2. Explore **13 synthetic meetings**. Choose **Action items** to see who owns each task. Select a result to see its context.
3. Open **Settings** and try **Notes only**. Changes in the preview disappear when you reload.

The demo works offline with no account, device or microphone. Sample questions replay saved results. Other queries use literal matching. [Take the illustrated tour →](docs/guide.md)

## Set up your own meeting room

**Developer preview · Mac companion + Tiiny Pocket 128S**. Start with a Mac with Xcode Command Line Tools and an existing verified SSH alias for the Pocket desktop user. Check [the Pocket requirements](docs/setup.md#before-you-install), including system Python 3.11, the graphical session and local models.

```sh
git clone https://github.com/triskn/everrec-24.git
cd everrec-24
python3 everrec.py setup pocket
python3 everrec.py key
python3 everrec.py check
```

Replace `pocket` with your SSH alias. Setup builds the Mac app, verifies two pinned voice packages and initializes a **paused** installation. Enter the Tiiny API key at the hidden Pocket prompt. [Air-gapped setup and troubleshooting →](docs/setup.md)

Open **EverRec 24** in your home folder’s **Applications** directory. Review what may leave Pocket. Recording requires a separate, time-limited [start command](docs/setup.md#record-your-first-meeting) and everyone's permission. To stop the microphone, use **Pause** on Pocket or run `python3 everrec.py pause`.

## What happens after a conversation?

| On Pocket | On your Mac |
| --- | --- |
| Silero VAD detects sustained speech during an authorized window. About 20 seconds of silence closes a meeting. | Choose a notes template, schedule and transfer policy. Review changes before applying them. |
| Qwen3-ASR-1.7B produces timed text and speaker labels. Qwen4-35B-A3B extracts decisions and actions. | Pull verified files on demand, or enable a 45-second background check. Read Markdown in your favorite editor. |
| Optional local search combines keywords and Qwen3-VL-Embedding-2B over the notes you approve. | Find the original passage, compare decisions across meetings or see when the evidence is insufficient. |

### From discussion to follow-up

[![Action items with owners and deadlines beside their source meeting](docs/images/actions.png)](docs/images/actions.png)

<table>
<tr><td width="50%"><a href="docs/images/templates.png"><img src="docs/images/templates.png" alt="Note template with language, length and a layout preview"></a></td><td width="50%"><a href="docs/images/settings.png"><img src="docs/images/settings.png" alt="Recommended draft with Notes only and seven-day retention"></a></td></tr>
<tr><td><strong>Choose what goes into a note.</strong> Start with six templates and add up to four custom sections.</td><td><strong>Choose what leaves the room.</strong> The seven-day rule shown here is a suggested draft. It takes effect only after confirmation.</td></tr>
</table>

All screenshots use the English sample library. [See a real device-generated note from synthetic speech](docs/example.md).

## Privacy and limits

- Installation leaves capture paused, search off and audio set to manual removal. The default transfer scope is notes with minimal metadata and checksums. Automatic Mac polling is opt-in.
- While detection is active the microphone is **on**. Speech detection can pick up a nearby conversation. Tell everyone in range, keep the Pocket indicator visible and pause between sessions.
- Pocket calls its own model API. A missing model can delay processing. There is no cloud inference fallback. Device storage and downloaded copies need separate protection.
- The name “24” describes the maximum window in hours. Windows do not renew automatically. [The replay tests](docs/testing.md) cover synthetic inputs and interrupted transfer. Continuous 24-hour operation has not been validated.

## For developers

Run `python3 -B -m unittest discover -s tests -v` without a Pocket. The [source map and validation notes](docs/testing.md) explain which tests use local fixtures and what was measured on hardware.

[Report a reproducible issue](https://github.com/triskn/everrec-24/issues/new) using synthetic examples. Please keep meeting content, keys and device identifiers off GitHub.

[Third-party credits](docs/credits.md)

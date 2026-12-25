# Set up EverRec 24

[Home](../README.md) · [User guide](guide.md) · [Privacy](privacy.md)

[Try the browser demo](https://triskn.github.io/everrec-24/) before installing. For fully offline use, open [demo.html](../demo.html) from the project folder. Both use the same sample library and require no microphone or Pocket.

## Before you install

| You need | How to check |
| --- | --- |
| A Mac with macOS 13 or later, Git, Swift and Apple’s Python | Run `xcode-select -p`, `xcrun swiftc --version` and `/usr/bin/python3 --version`. If the tools are missing, run `xcode-select --install`. |
| A Tiiny Pocket 128S using the built-in microphone | Linux ARM64, system Python 3.11, NumPy, PyGObject with GTK 3, PulseAudio-compatible `pactl`, FFmpeg with Pulse input, systemd user services, SQLite FTS5, `ionice`, `nice` and `timeout`. Leave over 20 GiB free on the home volume. |
| A logged-in Pocket desktop | A visible microphone indicator is required. A headless SSH session alone cannot provide it. Keep other capture apps closed. |
| Compatible models and a Tiiny API key | Start `Qwen/Qwen3-ASR-1.7B` and `Qwen/Qwen4-35B-A3B` in TiinyOS. For semantic search also start `Qwen/Qwen3-Vl-Embedding-2b`. EverRec uses the device loopback API on port 80. |
| A verified OpenSSH connection | Use an existing SSH alias for the **desktop user** with key authentication. The tool will not log in as root or accept an unknown server key. |

This preview targets the specific built-in Pulse source in [device.py](../src/device.py). Different firmware, audio profiles or model API versions may require an adapter. Do not point the installer at a Pocket already running another recorder.

### Optional second transcript

Most users can leave the model setup above as it is. EverRec groups voices with NumPy and checks cited text on Pocket. If your Pocket already has `OpenMOSS-Team/MOSS-Transcribe-Diarize` and enough capacity to keep the required models running, start MOSS in TiinyOS before processing a meeting to enable an extra check. Leave MOSS stopped to skip it. No extra Mac preference is required.

EverRec checks whether MOSS is running and sends only blocks with a cited task to the local model. It never starts or downloads MOSS. A failure can delay the note, then processing continues with the primary transcript. The `cross_check` field in `minutes.json` reports the state, blocks and model call time. Existing notes are unchanged. [See how to interpret the prompts](guide.md#when-the-name-or-the-wording-is-uncertain).

### Verify SSH once

If your alias is already configured, skip the example. Otherwise adapt this entry in `~/.ssh/config` using the host, port, login and key you already use for your Pocket.

```sshconfig
Host pocket
    HostName YOUR_POCKET_HOST
    User YOUR_DESKTOP_USER
    Port YOUR_SSH_PORT
    IdentityFile ~/.ssh/YOUR_POCKET_KEY
    IdentitiesOnly yes
```

Run `ssh pocket` on your Mac. On first connection, verify the server fingerprint with the device owner before accepting it. Once connected, type `exit` to return to the Mac.

Run these commands **on the Mac**. The first checks the Pocket environment without opening the microphone.

```sh
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes pocket '/usr/bin/python3 --version && pactl list short sources && df -h "$HOME"'
git clone https://github.com/triskn/everrec-24.git
cd everrec-24
```

You can also [download the ZIP](https://github.com/triskn/everrec-24/archive/refs/heads/main.zip), extract it, and open a terminal in the extracted folder.

## Install once

```sh
python3 everrec.py setup pocket
python3 everrec.py key
python3 everrec.py check
python3 everrec.py status
open "$HOME/Applications/EverRec 24.app"
```

- **setup** builds and locally signs the app, downloads two pinned packages on the Mac and verifies their SHA-256 digests. It copies a limited set of files to the Pocket over SSH. Installation creates user service definitions. It leaves capture paused with no active window.
- **key** opens a hidden SSH prompt. Paste the Tiiny API key there. It is stored as a private file on Pocket. Never put it in the repository or a shell command.
- **check** checks the runtime, session and local models. Embedding is optional. It does not record anything.
- **status** reports the capture window, last recorder state and queue counts. A fresh install has no end time and no active capture service. Check the visible indicator on Pocket during a session.

For a **Mac-only build**, run `python3 everrec.py build` and open `build/EverRec 24.app`. Choose **View sample library**. Building alone does not pair a device.

### Air-gapped setup

On a connected Mac, run `python3 everrec.py prepare` in this checkout. Transfer the source and the resulting `build/packages/` folder to the offline Mac. With all required system tools, device models and local SSH already available, use `python3 everrec.py setup pocket --offline`. A missing or altered package stops setup. Continue with **key**, **check** and **status** above. No Python package installer runs on the Pocket.

## Record your first meeting

Get agreement from everyone in microphone range and review **Settings** first. Choose a short window. The following example allows automatic speech detection for up to 30 minutes and turns on the microphone immediately.

```sh
python3 everrec.py start 30 --consent
python3 everrec.py status
```

Look for **Microphone on** or **Recording** on Pocket. A few seconds of speech trigger a recording. After roughly 20 seconds of quiet, the meeting enters the processing queue. Detection continues within the window. Longer sessions can split at two hours. The first few seconds of input initialization can be missed.

**To stop capture**, click **Pause** on Pocket or run the first command below and verify the state. A disconnect or a closed Mac lid does not stop the Pocket microphone.

```sh
python3 everrec.py pause
python3 everrec.py status
```

During the original window, with renewed agreement from everyone, `python3 everrec.py resume --consent` can resume detection. It does not extend the deadline. A new window requires a fresh start command after the old one expires. A reboot invalidates the window. There is no daily automatic start.

## Collect the results

```sh
python3 everrec.py sync
python3 everrec.py sync verify
open "$HOME/EverRec 24/Meetings"
```

Open `minutes.md` in a meeting folder. The default transfer contains Markdown, JSON notes, minimal capture metadata and a checksum manifest. A receipt is created locally.

For automatic pull at login and every 45 seconds while the Mac is awake, run `python3 everrec.py sync on`. Disable it with `python3 everrec.py sync off`. The agent uses the SSH alias and must be able to authenticate without prompting. Incomplete transfers can resume. Existing Mac files are rechecked before a receipt is acknowledged.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| SSH fails | Verify the alias, host fingerprint and key with the read-only SSH command above. Keep strict host checking enabled. |
| Setup stopped after the device installed | Use `python3 everrec.py pair pocket` to attach that existing installation if the Mac app was not installed. Check for a conflicting app first. |
| The Pocket panel is missing | Sign into the Pocket desktop and check `systemctl --user status everrec24-panel.service` there. The input service needs a fresh, visible indicator. |
| Input is busy or muted | Check the Pocket sound settings, close other capture programs and confirm the built-in source. Check status before resuming. |
| Notes have not appeared | Check `python3 everrec.py check`, then `status`. A pending model job needs the local models running. After a reboot use the queue recovery command below. |
| Mac library is empty | Check the local Meetings folder first. The interactive library requires a connection and separate permission for search. See [the guide](guide.md). |
| Mac transfer reports a conflict | Do not edit receipt-backed files in place. Preserve edits elsewhere and check the transfer scope, disk space and checksum report. |
| An installation already exists | Setup refuses to overwrite managed directories. This preview has no in-place updater. Keep the original installation and data until you have a recovery plan. |

To run just the pending processing queue after logging back in to Pocket, use `ssh pocket 'systemctl --user start everrec24-processor.service'`. This does not start the input service.

For stopping services and locating copies, see [data and privacy](privacy.md).

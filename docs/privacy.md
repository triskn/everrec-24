# Data and privacy

[Home](../README.md) · [Setup](setup.md) · [Meeting library](guide.md)

**Speech detection listens while armed.** It cannot tell a formal meeting from people passing by. Obtain agreement from everyone in range, ensure the device indicator is visible and pause when someone asks. The scheduling controls can narrow an authorized window. They cannot start one.

## Browser demo

[The public demo](https://triskn.github.io/everrec-24/) loads one HTML file from GitHub Pages. Opening the site makes a normal request to GitHub. The demo uses only fictional meetings, keeps your input in the tab and has no microphone access, analytics or connection to a Pocket. Reloading the page resets the sample library. Use [demo.html](../demo.html) locally if you want to skip even the initial web request.

## Data flow

| Stage | What happens |
| --- | --- |
| Setup | The Mac downloads two checksum-pinned voice packages from the Python package host, unless cached. SSH carries the selected files to Pocket. The demo requires neither step. |
| Detection | FFmpeg reads the microphone on Pocket. The detector keeps about four seconds of pre-roll in memory. A trigger can include audio from before the first detected word. |
| Processing | Pocket writes meeting files and queue state under its desktop account. The application sends model requests to `127.0.0.1:80` on Pocket. A missing model does not redirect requests to an online provider. |
| Transfer | Mac pulls a policy-filtered bundle over SSH. Notes-only mode includes a Markdown file, structured notes, minimal capture metadata and a manifest. The Mac creates a receipt after verification. |
| Search | Approved passages and results are visible on the Mac during a query. Optional meeting memory keeps vectors, term hashes and indexing metadata on Pocket. They are sensitive derived data. |

**At installation** the microphone is paused, library access is off and original audio is kept until removed. The recommended settings draft proposes a seven-day retention period, notes-only transfer and individual search approval. Review the entire draft before applying it.

![Sample draft showing notes only and a seven-day retention period](images/settings.png)

### Voices and review prompts

The grouping step computes pitch and frequency features in memory on Pocket. It can compare adjacent audio blocks in one meeting. EverRec writes anonymous labels to the transcript and keeps no voice enrollment or cross-meeting profile. The original recording and its primary transcript remain sensitive. Their retention rules still apply.

If [MOSS is already running](setup.md#optional-second-transcript), the app can send a whole local block of up to 150 seconds containing a cited task to that second model on Pocket. EverRec discards the second transcript after the check. It can save a review flag, a listening time and processing statistics in the notes. The two names in the public demo come from synthetic test data.

**Notes only** may include these warnings and times. They do not grant permission to download audio. A disputed owner is withheld from the structured task, but the primary transcript, a summary or another passage may still mention a name. Field checks do not anonymize a meeting.

### Meeting edits

The Mac receives approved summaries, note excerpts and available cut times over the existing SSH connection. Pocket reads line times locally. Editing needs no raw audio or transcript text on the Mac. A gap hint uses timing only. Opening an eligible comparison sends the two titles, short summaries and gap to the existing model on Pocket. Only you can confirm an edit.

Pocket stores an owner-only edit history at `store/boundaries.json`. It contains identifiers, integrity checks, line ranges and times. It contains no meeting text or audio. Each view checks the current permission of every source. A mixed-access merge uses the more restrictive scope. Removing a source from library access drops dependent edits and prunes obsolete index entries. Clearing the search index alone leaves edits in place. Synced files keep their original boundaries.

### What changing a rule does

- A new recording saves its own policy. Export uses the narrower of the recorded scope and current transfer permission. A later change to full export cannot expand a notes-only capture.
- Automatic expiry applies to the original audio of eligible processed meetings. Its clock starts when processing finishes. The expiry task runs periodically in the Pocket user session. An offline device, a pending job or a failed integrity check can delay removal.
- Changing the retention draft does not retroactively rewrite previous meetings. Expiry leaves transcripts, notes and other metadata. Clearing an index leaves original files. Neither action removes copies on another device or its backups.
- Transcripts and summaries can contain personal information or errors. Verify sensitive decisions before acting. Application-level disk encryption and secure erasure are outside this preview. Protect both accounts and exclude private folders from unwanted cloud synchronization.

### File locations

| Machine | Location |
| --- | --- |
| Pocket program and data | `~/.local/share/everrec24/`, with meetings in `store/meetings/` |
| Pocket model API key | `~/.config/everrec24/token` with owner-only file access |
| Pocket service definitions | `~/.config/systemd/user/everrec24-*` |
| Mac app | `~/Applications/EverRec 24.app` |
| Mac drafts, preferences and SSH alias | `~/Library/Application Support/EverRec24/` |
| Mac meeting bundles and receipts | `~/EverRec 24/Meetings/` |
| Optional Mac polling agent | `~/Library/LaunchAgents/local.everrec24.pull.plist` |

## Pause or retire an installation

On the Mac, run `python3 everrec.py pause` and check `python3 everrec.py status`. If the connection fails, use the visible Pocket control. Turn off scheduled pulls with `python3 everrec.py sync off`.

To stop the idle services after confirming that processing has finished, run the following **on Pocket**.

```sh
systemctl --user stop everrec24-input.service everrec24-panel.service everrec24-processor.service
```

If you also intend to stop future retention checks, run `systemctl --user disable --now everrec24-expiry.timer` on Pocket. This leaves existing audio in place. Review retained files before removing the app, user units or its key. Move the complete program and data directory together if you need a backup. Never upload it to an issue.

The application limits its own inference requests to loopback. These checks do not establish the network behavior of the whole operating system, firmware or other services. This project has not undergone an independent privacy audit.

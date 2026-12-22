# A tour of the meeting library

[Home](../README.md) · [Install](setup.md) · [Data and privacy](privacy.md)

[Open the interactive demo](https://triskn.github.io/everrec-24/) in your browser. Follow along with the same 13 sample meetings shown below. The demo never requests microphone access.

In the Mac app, choose **View sample library**. Use **Exit sample library** before selecting **Load from Pocket** to work with your own notes.

## 1. Catch up on a meeting

Select **Meetings → Customer Workshop: Location, Budget, and Logistics**. The team chose Boston because Seattle's room could hold only twelve people. Look for the $1,200 limit and the separate travel approval requirement.

![Sample workshop summary with the decision and budget conditions](images/workshop.png)

Compare the screen with the [Pocket-generated example](example.md). The preview is a fixed illustration. Model output can vary.

## 2. Follow a decision back to the meeting

[Follow the budget timeline](https://triskn.github.io/everrec-24/#history) or choose **What was the Orchid launch budget?** under **Try a sample question**. The September approval covered one location. The October review added a second site. The November sign-off replaced the previous ceiling. Open that latest entry to check the final amount.

![A three-step decision history for the Orchid launch](images/history.png)

For a follow-up list, choose **Action items**. Select Oliver's microphone check to see the surrounding discussion and deadline. Source line numbers help locate evidence. They do not guarantee correct wording or speaker attribution.

## 3. Test a question with no answer

Choose **Was the Paris lease renewed?** Related passages may appear even when none supports an answer. The interface keeps the candidate passages available for review.

![A sample question with related passages and an insufficient evidence message](images/refuse.png)

## 4. Set up the notes you want

In **Settings → More options → Note template**, choose General meeting, Weekly check-in, Decision review, Customer interview, Sales follow-up or Retrospective. Select English or Chinese, choose a length and optionally add up to four fields. Try a field called *Budget exceptions* with the instruction *Include exclusions and approvals that the speakers explicitly mentioned.*

![Template editor with a sample layout](images/templates.png)

Save on the Mac, then review and confirm the change with Pocket. The first processing attempt pins the active template to that meeting. Retries use the pinned version. A change affects jobs that have not started processing, including any waiting in the queue.

## 5. Decide what can be searched

**Reading a synced Markdown file does not require indexing.** The searchable library in the app queries Pocket over SSH. Start with one meeting.

1. Pause recording. In **Settings → More options → Schedule & access**, select **Read Pocket** and **Use current settings** to begin with the live policy.
2. Set **Files sent to Mac** and **Library access** to **Notes only**. Leave automatic inclusion off. Check the retention period and schedule.
3. Save the draft on Mac, review it with Tiiny and confirm. A local save alone changes nothing on Pocket.
4. Read Pocket again and grant notes access to one processed meeting by date. Return to **Meetings** and choose **Load from Pocket**.
5. For repeated search, open **Settings → More options → Meeting memory**. Build the index after reviewing the permissions. Refresh after adding more meetings. While indexing is incomplete, questions may require a refresh.

Search can use keywords, semantic similarity or both. Check the active mode when the embedding model is missing. Removing a meeting from search also removes its active index entries. Files already on your Mac stay in place.

## 6. Fix a meeting boundary

Open a note on the Mac and select **Edit meetings**. Editing your library requires a Pocket with editing support.

To practice, [review a suggested merge](https://triskn.github.io/everrec-24/#boundaries) or [split one note at 00:19](https://triskn.github.io/everrec-24/#split). You can also open `demo.html` offline, choose **Edit meetings** and select **Try a suggested merge** or **Try a split**. These examples use saved notes and speech times from a Pocket test with synthetic audio. The merge suggestion is precomputed. Reload to reset the demo.

- **Merge** shows the previous or next approved meeting. A short gap can also appear as a hint when you open a note. For separate recordings up to ten minutes apart, opening the comparison asks the running Tiiny notes model whether the discussion continued. If one note explicitly closes a meeting and the next explicitly starts a different one, a local rule can recommend keeping them separate without running the model. Check the two summaries and confirm the merge yourself. You can still merge manually if the model is unavailable.
- **Split** lets you move between verified speech timestamps. The clock skips gaps between files. Preview the nearest cited note on each side. An item stays with its earliest source line. Check entries marked **Review** for missing references or references that cross the cut. No valid second line means no split within that recording.
- **Undo** restores the previous grouping in the library. Undo later edits to either side first. Original notes remain accessible from the editor. A merged view supports up to 16 parts.

The library combines existing summaries or previews cited items after a split. Split titles come from the section’s own cited text and start time. A split can leave a part with no cited items. The original recording, notes, sync receipts and Mac exports stay intact. If you use meeting memory, follow the refresh link to update the index. You can browse current notes while a refresh is pending.

## Keyboard shortcuts

Use **⌘ K** in the Mac app to focus search. Use **Escape** outside the search box to clear the current query. Switch between English and Chinese in the upper-right corner. The language of generated notes is a separate template setting.

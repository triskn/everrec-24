# A tour of the meeting library

[Home](../README.md) · [Install](setup.md) · [Data and privacy](privacy.md)

[Download the offline demo](https://github.com/triskn/everrec-24/releases/download/v1.4.1-preview.1/EverRec-24-demo.zip), unzip it and open **EverRec 24.html**. Follow along with the same 13 sample meetings shown below. The demo never requests microphone access.

In the Mac app, choose **View sample library**. Use **Exit sample library** before selecting **Load from Pocket** to work with your own notes.

## 1. Catch up on a meeting

Select **Meetings → Customer Workshop: Location, Budget, and Logistics**. The team chose Boston because Seattle's room could hold only twelve people. Look for the $1,200 limit and the separate travel approval requirement.

![Sample workshop summary with the decision and budget conditions](images/workshop.png)

Compare the screen with the [Pocket-generated example](example.md). The preview is a fixed illustration. Model output can vary.

## 2. Follow a decision back to the meeting

Open **Try a sample question** and choose **What was the Orchid launch budget?** The September approval covered one location. The October review added a second site. The November sign-off replaced the previous ceiling. Open that latest entry to check the final amount.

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

## Keyboard shortcuts

Use **⌘ K** in the Mac app to focus search. Use **Escape** outside the search box to clear the current query. Switch between English and Chinese in the upper-right corner. The language of generated notes is a separate template setting.

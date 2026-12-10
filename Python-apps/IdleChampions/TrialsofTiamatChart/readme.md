WORK IN PROGRESS. 
- Date format: (Year-Month-Day).
- This app is possibly still inaccurate in some ways and may have issues.
- All data must be manually entered. It does not detect anything from the game.

2026-12-10 New SEPARATE app to inspect previous runs, so you can remove ones you don't want.
<img width="852" height="582" alt="image" src="https://github.com/user-attachments/assets/74d090eb-b9bc-4db2-b02f-0e64c37ce490" />


2026-09-23 update v7.3.4.3
- Added 2 new (blue) progress bars. One for total time left of 7 days and one for hours/minutes left for the current day.
- Also made a variable and moved the version to the top, but it may go away later if I use AI to modify my code.

<img src="https://github.com/LockMan007/PixelSwirl/blob/main/Python-apps/IdleChampions/TrialsofTiamatChart/ToMT_Tier_Progress_Calculator_(v7.3.4.3).png">

2026-09-08 update v7.3.4.2
- Reverted message about being "on track to win" or "on track to lose" to say only that and nothing else. I had used AI to help and it decided to spice it up with making bold claims about "historical" instead, that don't need to be determined and was incorrect and was without my request and without telling me it did so.

2026-09-08 update v7.3.4.1
- I think i finally solved the Best/Worst thing, also flipped the colors, green at top, red at bottom.

2026-09-06 update v7.3.4
- the Best/Worst thing is for sure not working right now.
- I'm not sure yet if it is messing up the chart also.
- I think I fixed it ending the time left before it's over.

2026-09-06 update v7.3.3
- I think I fixed it saying "Great/Best" when you are doing bad. (still testing)

2026-09-06 update v7.3.2
- I think I fixed filling in the area of previous runs at the bottom to go to 0%.
- I think I fixed it saying "Great/Best" when you are doing bad.
- Not visible in screenshot is the yellow progress bar that overlaps the green progress bar at the bottom, which shows how much HP will be remaining, since at this point, I have already secured the win, so the yellow bar is at 0% and not visible.
- <img width="602" height="734" alt="image" src="https://github.com/LockMan007/PixelSwirl/blob/main/Python-apps/IdleChampions/TrialsofTiamatChart/tiamat-chart-7.3.2.jpg">
----------------------

2026-09-06 update v7.3.1
- I think this fixes stuff.
- I tried to add projections for finished runs. (the gray area, run history).
- I tried to fix the problem with it resetting a run every Sunday by setting the start date and end date based on actual start date.
- I tried to fix the blue tracker location "update" location thing, but i think i got confused of what it was for, so who knows what i did.
- I tried to get the fastest and slowest win times to judge how well your run is doing, since before it was based on a vertical slice,  which caused it to say "BEST" even when you were doing very bad.
----------------------

2026-07-29 update: v7.3
- Known bug: says I am on the "best" when i am near the middle at the end. I think it is due to having runs that didn't have time logged at the last second. I'll work on coding it to extend the lines of incomplete runs.
- I fixed a lag issue that happened at the 1 second mark every second.
- I added checkboxes for auto-update for HP remaining and Time remaining.
- Added translucent yellow mark on crosshairs to always let you know where you are easier.
- I disabled the blue-tracker by default, but a checkbox to re-enable it.
- I did that because updating the HP/Time boxes would trigger and always on blue-tracker.
- Moved the Rating to below the gradient instead of on top of it, because that is more logical.
- Added orange bar of how much HP is left on the progress bar along with percentage to match the projection.
----------------------

2026-07-26 update: v7.2
- fixed mistake of not letting you start new runs. Added "new run" button and saves 1 week files, instead of daily files.
----------------------

2026-07-22 update: v 7.1 
- added indicator of best/worst of runs.
----------------------

2026-07-22 update v 7d-24
- ?
----------------------

Old version 
- shows the blue indicator, not shown in the example screenshot above, but it's still there.

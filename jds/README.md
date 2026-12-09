# Drop job descriptions here

Upload PDF, DOCX, TXT, MD or image files into this folder, either on github.com with
**Add file → Upload files** or with `git push`.

The **Convert JDs** GitHub Action then runs automatically. It:

* writes `output/jobs.csv` (one row per JD) and `output/jobs_items.csv` (one row per line),
* trains the model in `model/` on the new JDs and commits it back, so the next run is smarter,
* shows a summary table on the Action's run page.

The two sample files show how it works. You can delete them.

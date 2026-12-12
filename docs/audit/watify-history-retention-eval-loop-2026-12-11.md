# Watify eval loop: send history survives group and contact changes

Date: 2026-12-11. Origin: requirement check D-06 and probe check J-19 (deleting a group erased its send history).

Method: a legacy-style database is built with the committed code (groups, contacts, finished, failed, scheduled
and running jobs, recipient rows written without a name/number copy, as before phase 2). The code under test
then serves that database and the checks edit and delete groups and contacts through the API. Baseline = the
committed code from `git archive`; after = the working tree. Script `docs/audit/watify-eval/history_retention_eval.py`,
runner `run_history_eval.sh old|new`. Weights M=3 S=2 C=1.

## Result
Baseline **22%** (5/23) -> after **100%** (23/23). No check got worse.

| Check | Tier | What | Before | After |
|---|---|---|---|---|
| R-01 | M | renaming and changing a contact's number does not rewrite a past job's recipients | FAIL | PASS |
| R-02 | M | deleting a contact does not blank or drop them from a past job | FAIL | PASS |
| R-03 | M | a new contact that reuses a deleted contact's id does not take over the old record | PASS | PASS |
| R-04 | M | the website cannot delete a group that has a scheduled job (409 group_has_active_jobs) | FAIL | PASS |
| R-05 | M | ...and the scheduled job is still there afterwards | FAIL | PASS |
| R-06 | M | the website cannot delete a group while a job is running | FAIL | PASS |
| R-07 | S | a key cannot either (409 group_has_active_jobs, unchanged) | FAIL | PASS |
| R-08 | M | a group with only finished/cancelled jobs can be deleted | FAIL | PASS |
| R-09 | M | deleting the group does not delete its jobs: they still appear in the job list | FAIL | PASS |
| R-10 | M | a deleted group's job still opens, with its message and its recipient results | FAIL | PASS |
| R-11 | M | the job still says which group it was (name kept) | FAIL | PASS |
| R-12 | S | the job says its group was deleted (group_deleted) | FAIL | PASS |
| R-13 | M | the recipient's name and number survive the group delete | FAIL | PASS |
| R-14 | S | a key with jobs:read can still read it | FAIL | PASS |
| R-15 | M | a new group that gets the deleted group's id does not adopt its old jobs | FAIL | PASS |
| R-16 | M | the new group's own job list is empty | PASS | PASS |
| R-17 | S | the new group deletes freely (old jobs do not hold it) | PASS | PASS |
| R-18 | S | messages already sent still count toward the 24-hour cap after their group is deleted | FAIL | PASS |
| R-19 | S | sending to a deleted group is 404 | PASS | PASS |
| R-20 | S | the job list returns every job, deleted groups included (nothing missing) | FAIL | PASS |
| R-21 | S | after upgrading, every old recipient row carries its own name and number (backfilled) | FAIL | PASS |
| R-22 | S | after upgrading, every old job carries its group's name | FAIL | PASS |
| R-23 | M | the upgraded backend starts and serves the old database | PASS | PASS |

## What was wrong
- Deleting a group deleted its jobs and every recipient result (the ORM cascaded). The website did this even for a group with a running or scheduled job.
- Renaming or re-numbering a contact changed the name and number shown on past jobs; deleting a contact blanked them (old recipient rows only pointed at the contact).
- SQLite reuses the id of the newest deleted row, so a keep-the-jobs fix that left `group_id` alone would have handed the old jobs to the next new group (R-15 reproduced this).

## What changed
- **Jobs outlive their group.** On delete the group's jobs get its name (`send_job.group_name`) and a negative `group_id` (a value no real group can have, so ids being reused is harmless). No schema change beyond one new column; the relationship no longer cascades.
- **Active jobs block the delete** for the website as well as keys: `409 group_has_active_jobs` with the job ids. Cancel them on History first. The Groups page explains the refusal and its confirmation now says sent messages stay in History.
- **History reads without the group.** `/api/jobs` and job detail use an outer join; jobs carry `group_deleted` and show "(deleted)" next to the name. Renaming a group updates the name kept on its jobs.
- **Recipient rows are self-contained.** Every row keeps the name and number it was sent to. At startup, old rows are backfilled from the contact still in the database (idempotent), as are old jobs' group names.
- Messages already sent keep counting toward the 24-hour cap after their group is gone.

## Regression (all pass)
smoke_sending 22/22, smoke_phone_time, wa_health_eval 21/21, restart eval 15/15, agent_api_eval 61/61,
agent_send_eval 36/36, check_api_docs, vitest 20/20, tsc clean. `docs/API.md` documents the delete behaviour.

## Limits and open items
- Rows whose contact was already edited or deleted **before** the upgrade cannot be repaired: the backfill copies what the contact says now, and orphaned rows stay without a name. Groups already deleted before the upgrade took their jobs with them; nothing can bring those back.
- Contacts themselves are still hard-deleted with their group (no soft delete); only the history of sends is kept, with the name and number as sent.
- The website cannot yet list or filter history by a deleted group (the old id is gone); it shows in the full list.
- Not looked at in a browser: the "(deleted)" label and the refusal message are type-checked only.

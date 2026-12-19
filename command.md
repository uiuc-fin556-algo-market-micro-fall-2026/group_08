# Commands for the daily runs

Run these inside the `burst` folder. On Mac or Linux type `python3` instead of `python`. First-time setup is in `README.md`.

## Every day at once

    python box_pipeline.py list                                        # dates that have CME + IEX + Nasdaq
    python box_pipeline.py run                                         # every ready date, one after another
    python box_send.py check --from 2025-02-03 --to 2025-04-30         # preview the upload, sends nothing
    python box_send.py send  --from 2025-02-03 --to 2025-04-30         # upload every finished day

- `run` with no dates does all ready dates (57 on 19 Dec 2026).
- You can stop it with Ctrl+C. Run the same command again and it continues: finished days are skipped.
- Only one day of raw data is kept at a time. It is deleted after the 2 result files are saved.
- `send` skips files already on Box. It never deletes or replaces anything there.

## One day

    python box_pipeline.py run --days 20250304
    python box_send.py send --days 20250304

## Some days, or a date range

    python box_pipeline.py run --days 20250304,20250305,20250306
    python box_pipeline.py run --from 2025-03-04 --to 2025-03-14       # weekends are left out
    python box_send.py send --from 2025-03-04 --to 2025-03-14

## Repeat a finished day

    python box_pipeline.py run --days 20250304 --redo

If that day is already on Box with different content, `send` refuses it. Delete the old file on Box first.

## Results over all finished days

Leave out the dates to use every finished day, or add `--from` and `--to`. These read the files in `box_results/` on the same computer.

    python box_summary.py                                              # average moves
    python box_summary.py --vol                                        # the same, bursts sized by the previous day's volatility
    python burst_delay.py                                              # delay per symbol, Nasdaq: delay.csv and delay.png
    python burst_view.py --day 20250303 --time 09:49:32 --show         # exact quotes around one burst

## Check progress

`box_pipeline.log` has one line per day: `OK`, `SKIP` (a file is missing on Box) or `FAILED` (with the reason).
Failed days are not marked as finished, so running the same command again retries them.

    tail -f box_pipeline.log                       # Mac or Linux
    Get-Content box_pipeline.log -Wait             # Windows PowerShell

## What you get

    box_results/<day>/bursts_<day>.csv             one row per burst
    box_results/<day>/reactions_<day>.csv          one row per burst x exchange x symbol
    box_results/days.csv                           one row per day: burst counts and volatility

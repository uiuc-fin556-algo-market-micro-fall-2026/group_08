# Commands

Kit folder: `/home/dishant4/Desktop/gitlab_repos/fin556-pcapkit`

## Upload to Box

Login is already set up in `.env` (git-ignored) and renews itself. Default folder: `448525405484`.

Upload (run from the kit folder):
```
cd /home/dishant4/Desktop/gitlab_repos/fin556-pcapkit
python3 engine/box_upload.py put sample.txt
python3 engine/box_upload.py put file1 file2 ...
python3 engine/box_upload.py put out/*.parquet
```

Upload from any folder:
```
python3 /home/dishant4/Desktop/gitlab_repos/fin556-pcapkit/engine/box_upload.py put sample.txt
```

Upload to a different Box folder (id is the number at the end of the folder's URL):
```
python3 engine/box_upload.py put sample.txt --folder 123456789
```

Check / list:
```
python3 engine/box_upload.py whoami
python3 engine/box_upload.py ls
```

Login again (only if unused for 60 days, or you get "run: ... login"):
```
python3 engine/box_upload.py login
```

## CME March pipeline (parse -> Box)

Start / resume, N days at the same time (max 4; skips days already uploaded, never does a day twice):
```
nohup python3 engine/pipeline_parse_and_upload.py process_days 3 --from 20250301 --to 20250331 > /student_work/dishant4/pipeline.out 2>&1 &
```
After a STOP (failed day), fix the cause, then add `--retry-failed`.

Progress (% of every day being parsed, days done/failed):
```
bash engine/progress.sh
watch -n 60 bash engine/progress.sh
```

Logs:
```
tail -f /student_work/dishant4/pipeline.log
tail -f /student_work/dishant4/cme_direct.log
```

Stop everything:
```
pkill -f pipeline_parse_and_upload.py; pkill -f cme_direct.sh; pkill -x mdp3_fast3
```

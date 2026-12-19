# Evaluation: custom-recorded 1-hour local test set

## Recording protocol (what judges will ask about)
- **Size:** about 350 clips × about 10 s ≈ 60 min. The report prints the exact total minutes.
- **Speakers:** at least 6 people, mixed gender and age, different native languages. Use a consistent `speaker` ID such as `spk01`. Get each person's consent before recording.
- **Places:** record about 70% in real noise (bus stop, metro platform, market, traffic, inside an auto) and about 30% indoors. Label each clip `clean`, `noisy` or `very_noisy`.
- **Language mix:** mostly your main mix (e.g. `kn-en`), plus some `hi-en` and `te-en`.
- **Spontaneous speech:** don't read from a script. Show the speaker a scenario card ("you want 2 metro tickets from Majestic to Whitefield tomorrow morning") and let them say it their own way.
- **Coverage:** every intent, including `UNKNOWN` (chit-chat or noise only), short follow-ups ("houdu", "3 jana") and cancellations.
- **Labels:** the transcript exactly as spoken (English words in Latin script, Kannada/Hindi words in native script), the gold intent, and only the slots that were actually said. Write dates and times as ISO, e.g. `{"from_location":"Majestic","to_location":"Whitefield","transit_mode":"metro","passengers":2,"travel_datetime":"2026-12-19T09:00"}`.
- **No tuning on the test set:** keep `eval/data` for the final numbers only. Tune prompts on a separate small dev set.

The app's **Test Set** page records raw audio (browser noise suppression off) and appends to `eval/data/manifest.csv`.

## Run
```bat
cd backend
venv\Scripts\activate
python ..\eval\eval.py --oracle
```
`--oracle` also runs the understanding step on your reference transcripts. That separates errors caused by speech recognition from errors caused by understanding.

Output goes to `eval/results/<timestamp>/`:
- `report.md`: tables you can paste into slides
- `metrics.json`
- `predictions.jsonl`: one line per clip, useful for error analysis

Note: WER on code-mixed speech depends on script choice. Sarvam `codemix` mode writes English words in Latin script, so write your references the same way. CER is reported too because it is more forgiving of spelling variants.

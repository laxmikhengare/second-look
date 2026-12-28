# Second Look

**A drone security agent that double-checks its own alerts.**

Live app: https://second-look-guard.vercel.app

Simple rules raise alerts on drone footage. An AI agent then takes a second look at the full-size pictures and at the same spot earlier in the day. It gives one of three answers:

| Answer | Meaning |
|---|---|
| **Needs a person** | Nothing visible explains it. The alert comes with evidence and one recommended action |
| **Stopped** | A harmless reason was found. The alert stays visible with that reason |
| **Can't tell** | The checks disagreed, one is missing, or the place could not be seen well enough |

Fire, smoke, a person lying down or a weapon is never stopped by the AI.

## Example

A rule reported a person who had not moved on the grass and might need help. The second look found a red fire hydrant.

![A road crew the rules raised an alert about](docs/evidence/road-crew.jpg)

*Another alert: people staying in the bus pull-in. The second look saw vests, cones and a pickup, and stopped it as road work.*

## What the app shows

- **Today:** every alert, the reason, the evidence, a timeline and a replay of the day
- **Search:** all 914 pictures by time, place, object or words
- **Ask:** questions about the day. "Not seen" is only allowed if a drone was watching that place the whole time
- **Try it:** type a frame such as "Smoke coming from the roof" and see which alert it raises
- **Proof:** the test results, including every mistake

## How it works

![Architecture](docs/report/architecture.png)

1. Find people and vehicles in full-size pieces of each 4K picture.
2. Place them on one shared map, so both drones know "the same spot".
3. Store every picture in a searchable SQLite index.
4. Run the rules in time order, without looking ahead.
5. Give each alert three separate AI checks. All three must agree before an alert is stopped.

Numbers come from the index and words come from the model. Plain code checks the limits.

## Results

The instructions were tuned on the morning, then frozen. The evening is the test.

| | False alarms | Stopped | Can't tell | Sent to a person |
|---|---|---|---|---|
| Evening (test) | 20 | 16 | 3 | 1 |
| Morning (tuning) | 12 | 10 | 1 | 1 |

**Limits of this test**

- No evening case was a real alert, so it is unknown how often a real one would be wrongly stopped.
- 6 of the 72 evening checks were made by Claude Opus 5.6, because Gemini's free daily limit ran out. Same instructions and limits, but the first two answers of those cases were known by then.
- The labels were proposed by an AI, then checked and approved by the author.
- Night pictures, bad weather and other sites were not tested.

## Tech

Python 3.12, FastAPI, SQLite with full-text search, YOLOX, OpenCV, Google Gemini, plain HTML/CSS/JavaScript, Vercel.

## Project layout

| Folder | What is in it |
|---|---|
| `guard/` | Rules, second look, questions, typed frames, index |
| `pipeline/` | From video to index, alerts and website files |
| `eval/` | Test cases, labels and results |
| `public/` | The website |
| `simulated/` | A typed day and night |
| `tests/` | Automatic tests |
| `docs/` | Report and build log |

## Run it

The footage, the index and the generated website files are too large for this repo. A fresh copy therefore needs the pipeline to be run before the app shows a day.

With those files in place:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt uvicorn pytest httpx
.venv/bin/uvicorn app:app --port 8000
```

Live AI answers need a Gemini key in the environment variable `GEMINI_API_KEY`. Without one, the app shows saved answers and matching pictures.

Run the tests:

```bash
.venv/bin/python -m pytest -q
```

## Credits

- Footage: [MEVA dataset](https://mevadata.org/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), filmed with actors. Pictures were made smaller, with boxes and labels added.
- The telemetry, the house rules and the typed day and night are simulated.
- Built with the help of Claude Code. Gemini is the model inside the product; six evening checks were made by Claude.

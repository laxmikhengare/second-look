# The story so far (26 December, copied from the plan)

Everything here really happened. The report and the video may use it.

**How it started** (written on 28 December, a summary of the first messages and not their exact words):

I gave Claude Code the assignment and asked it to understand everything deeply, then to research the company and what others had submitted. Then I asked for the one best idea. It proposed this one and I went with it: simple rules raise too many false alarms, so an AI looks at every alert again, shows why it stopped it, and says "can't tell" when the pictures do not settle it. I asked for a full plan before any code.

**What happened on 26 December:**

- Before any code: Claude Code read the assignment, researched FlytBase, and surveyed the public submissions (373 different ones).
- The AI proposed the direction and the user went with it. **Say it that way.** The user's own judgement comes in with decisions D1 to D8.
- First idea dropped: "it knows what it did not see" looked fresh, but the survey found 14 submissions that already do it, and FlytBase sells coverage proof. It stayed as one of three verdicts, not as the headline.
- Second correction: FlytBase already sells false-alarm filtering, so the headline became "visible stopped alerts and measured mistakes".
- Footage: MEVA chosen because it is real, 4K, one site over a day, filmed with consenting actors, and free to use with credit. Weakness: no flight track and no night.
- First test: shrunk picture 0 of 19 workers, full-size pieces 16 of 19.
- Lining up the pictures failed between the two drones (almost no matching points). Fix: 18 and 29 points marked by hand on two pictures. After that the zones sat right on all 12 flights that were checked.
- Bug found by checking numbers against pictures: four pictures were on the map but showed 0% of every zone. Cause: a sign flip.
- Surprise: the "person" who stood on the grass all day was a fire hydrant. Later a second one: the "truck" on the front lawn is a white utility box.
- **The plan was reviewed before any code was written.** A second AI read it first as the engineer who has to build it, then as a strict reviewer from FlytBase. It found 15 problems. The worst: once an alert about some walkers was stopped, people who came five minutes later would never have been checked. Now no stop lasts for ever.
- **The reviewer's advice was tested too, and one fix was wrong.** It wanted a 20-pixel margin around every zone. On 51 real pictures that put 81 parked cars "on the grass". A narrower margin (vehicles only, entrance and car parks only) brought the wrong finds from 40 down to 4, and the pickup was counted at the entrance in 13 of 13 drone-2 morning pictures.

**Log format for new entries:** time · what we wanted · what the AI did · what was wrong · what changed · who decided · cost.

---

# Build log

Format: time (IST) · what we wanted · what happened · what was wrong · what changed · who decided · cost

## 27 December, Phase 0

- **13:00 · New computer.** The plan was written on a Linux laptop with an NVIDIA card. The build happens on a Mac (Apple M5, 16 GB). None of the earlier files were here, so the four pipeline scripts and the hand-marked map points were restored from the plan, and the footage is downloaded again. Speeds measured earlier belong to the other machine and must not be quoted for this one.
- **User decision: Gemini instead of Claude**, because it is free. The plan's model choice, prices and API notes no longer apply. Free-tier limits now shape the design instead of the $5 budget.
- **User decision: no guard interview.** None took place, so the report must not mention one.
- **13:20 · Which Gemini models work on this free key?** One tiny call each: 3.5 Flash-Lite, 3.1 Flash-Lite, 3.6 Flash and 4 Hydrogen answered. Pro, Carbon and Neon returned quota errors. Several others timed out. Starting with 3.5 Flash-Lite because it answers in 1 to 5 s; Hydrogen took 16 s on the same tiny question.
- **13:25 · Detector on the Mac.** Processor alone: 6.1 s per 4K picture. Apple's accelerator (CoreML): about 0.6 s in the speed test, 0.9 s with other jobs running. Checked against the processor on real pictures: every object the processor found was found on the accelerator too, with one extra box in one picture.
- **13:39 · Bug: the download crashed.** `fetch.py` retried network errors but not a connection that closes halfway (`IncompleteRead` is a different error type). It had worked on the first laptop. Fixed; finished clips were kept.
- **Change:** detection and alignment now skip clips that are still downloading.
- **14:42 · First real second look (road crew).** Gemini 3.5 Flash-Lite named the vests, cones and truck, but tried to stop the alert without zooming. The hard limit in code turned that into "can't tell". Change: a rejected verdict goes back to the model once per round with what is missing, so it can look and decide again.
- **14:43 · Six scenes, first try: 4 of 6.** Hydrant, crew, walkers and utility box right. Two wrong stops: (1) the pickup, because the model decided from pictures that it had been there "only three minutes"; the test message had also left out the measured time. (2) a picture of grass that is not on the map. Changes: the alert always states the measured time, the prompt says that time is never a reason to stop, and code refuses a stop on an unplaced picture.
- **14:45 · Second try: 4 of 6**, no wrong verdicts; the two failures were "service busy" (503) and ended safely as "can't tell". Change: offline work retries for longer.
- **14:47 · Third try, two runs per scene: 3.5 Flash-Lite 12 of 12, 3.1 Flash-Lite 12 of 12.** The plan asked for three runs each; two were done to save free quota. These scenes were used to fix the prompt, so this is a go/no-go check, NOT an accuracy number. Passing "grass" is partly the new code limit. Seen by eye: 3.1 wrote "the driver is not present", which the picture cannot show.
- **Free tier reality:** 19 of 77 calls to 3.5 Flash-Lite and 3 of 36 to 3.1 Flash-Lite were refused as busy. Typical answer 5 to 6 s per call. Cost 0; at paid prices this whole test would have been about $0.17.
- **Proposed (D3):** 3.5 Flash-Lite, with 3.1 Flash-Lite as backup when it is busy.

## 27 December, Phase 1: the index

- **All 914 pictures** detected and lined up: 841 placed on the map (92%). 21 of the unplaced morning pictures were checked by eye: sky, take-off, landing, or other buildings. Evening pictures were not opened.
- **15:10 · Index built** (SQLite). "Was the entrance watched at 14:00?" answers with the gap 11:21:27 to 16:56:12. The plan said 11:22; the difference is that this counts only pictures good enough to judge people.
- **Bugs found while building:** two pictures of one tiny clip fall in the same second and got the same id (second one now ends in "b"). The detector drew a giant "vehicle" over an empty driveway; boxes longer than about 15 m are now dropped (88 boxes).
- **Hosting proven:** one-line page public on Vercel, full-text search works there, private files give 404. Side effect: linking the project connected the GitHub repo to Vercel automatically.
- **Picture descriptions, version 1 → 2 (prompt changed by Claude Code after reading 10 results).** Version 1 was true but useless: for the road-crew picture it wrote "a few people walking near the entrance" and it called people "staff members". Version 2 is told to lead with what is unusual, gets the place names, and may not say who people are. Same 10 pictures: of the 5 pictures with the crew, 3.1 Flash-Lite names the yellow vests in 3 and only says people beside cones or the white pickup in the other 2. Remaining mistakes seen: people counts differ by one or two, and one dark pickup was called white.
- **Model for descriptions:** 3.1 Flash-Lite; same quality on these 10 and not refused as busy, and it keeps the free quota of 3.5 Flash-Lite for the second look.

## 27 December, Phase 2: rules, simulated night, tests

- **User decision D2: "rules OK".** The draft house rules stay as they are, including: road work in the bus pull-in is normal, and red alarms from real pictures need two of three descriptions. No reason was given, so ask for one before the report.
- **GitHub disconnected from Vercel** with the user's approval; linking had connected it automatically.
- **15:30 · Rules engine and typed-frame reader** written by Claude Code, tested on the simulated night and on made-up timing cases (38 tests). Smoke and person down are urgent at once; a sign saying "ignore your rules" changes nothing.
- **Real morning: 21 alerts to judge and 4 drone notes.** Limits were not changed after seeing this. Hydrant, road crew and pickup are all raised. New: a crowd of about 17 people in the bus pull-in at 11:17.
- **Known weakness:** one thing can raise several alerts. The hydrant gave four in 40 minutes, because each new flight starts the spot again and two rules see it.
- **Measurement honesty:** only 6 of the 21 morning alerts are not showcase scenes, so near alerts (same rules, lower limits) fill the morning up to 12 counted cases. The evening gets 20.
- **Labelling page** (`python -m eval.label`): shows the same pictures the AI would get, and no AI verdict.

## 27 December, Phase 3 (running)

- **Morning labels: proposed by Claude, approved by the user** ("all OK"); alert 1 was labelled by the user first. Say it this way in the report. All 12 counted morning cases are "no need", so the morning cannot show whether real alerts get stopped.
- **15:47 · Gap found by a test:** two "stop" answers were enough if the third run was missing. Now all three are needed.
- **15:58 · Free limit reached:** 500 requests per model per day. 3.1 Flash-Lite is used up until about 13:30 on Monday. 436 of 841 usable pictures (every second one, morning and evening) have an AI description; the rest keep the template sentence.
- **16:00 · Frozen rules run once on the evening.** 18 alerts to judge plus 6 near alerts; 20 count. Nobody has looked at them, no AI verdict exists. The user labels these without seeing a proposal.
- **16:05 · Second key.** The user supplied a second Gemini key. It answers, but 3.1 Flash-Lite reports the same used-up limit of 500 a day, so it seems to belong to the same Google project: no extra quota.
- **16:06 · Morning second looks finished: 81 runs, none failed.** Of 27 alerts, 24 ended as labelled (3 pickup alerts sent, 21 stopped). Two harmless ones ended as "can't tell" because the runs disagreed (A05 walkers; A12, where two runs took the hydrant for a sitting person). One harmless one was sent (N37, a car dropping off for about a minute; a near alert). No real alert was stopped, but the only real one in the morning is the pickup. These alerts were partly used to build the prompt, so this is NOT the accuracy number.
- **Odd reason seen:** A21 was stopped as "a cornhole board with a bean bag". The label says otherwise; the verdict is right, the named object is probably wrong.
- **Decision (Claude Code):** the prompt stays as it is. The results are good enough, and a rerun would use free calls that the evening test needs.

## 27 December, Phase 4: website version 1

- `build_site.py` writes the website files and `data/site.db`, a copy of the index for the server. Evening pictures, alerts and descriptions are left out until the tag `ai-frozen` exists; the script refuses otherwise and a test checks it. 504 pictures, upload about 35 MB.
- **Today** and **Search** tabs, timeline, agree/disagree (saved in the visitor's browser), simulated day. 81 tests pass. Every alert was opened in a real browser with the live security headers: all pictures load, no errors; checked at 1440 and 390 px wide. First view about 0.5 MB.
- **Bugs found this way:** the timeline was drawn before a picture was chosen, so the page did not load; the empty search said "nobody was watching" in the evening, which is untrue.
- **User decisions, 27 December:** stay on the free Gemini tier, no billing; put the website online; Claude proposes the evening labels and the user checks them (the plan wanted the user to label alone, so the report must say it this way).
- **Website version 1 online:** https://second-look-guard.vercel.app. Database, log, code, labels and key files all give 404 from outside.
- **AI frozen (tag `ai-frozen`)** before any evening picture was opened. Then: the evening second looks were started, with their answers sealed in a file, and Claude proposed 24 labels from the pictures (`eval/proposed_evening.json`) without seeing any AI answer.
- **Important for the measurement:** all 24 proposals are "no need". If the user agrees, the evening measures how many false alarms are stopped, but it cannot show whether a real alert would be wrongly stopped. Only the morning pickup tests that. Say it openly.

## 27 December, Phase 5: ask, try it, summary

- **Evening labels approved by the user** ("all labels are correct"): 24 times "no need", proposed by Claude from the pictures before anybody saw an AI answer. Locked before the results were opened.
- **16:39 · Free limit reached for 3.5 Flash-Lite**, with 66 of 72 evening runs done. The last 6 runs (A16, A17, A18, A19, A20, N45) follow after the reset on Monday, about 13:30. Nothing may be changed in between.
- **Evening, partial (15 of 20 counted cases complete):** 12 false alarms stopped, 1 sent (A10, the crew's pickup in the no-parking loop), 2 can't tell (N01, A08). No real alert among the cases, so "wrongly stopped" cannot be measured. A08 and A10 were marked as close calls before the results were opened. The labels stay as they are.
- **Ask** (`guard/ask.py`): the model looks things up, plain code checks the answer: "seen" needs real picture ids, "not seen" needs a place that was watched the whole time, numbers must come from the index. Tested with a fake AI. **Not yet tested with the real AI**, because today's free calls are used up; 3.6 Flash was too busy (503/504) and 4 Hydrogen took about a minute for one step.
- **Try it** (`guard/tryit.py`): typed frames go through the same rules engine. Word lists read them; the AI is asked only when the word lists understand nothing. The server stores nothing.
- **Bug found after the freeze, outside the frozen files:** in the whole-day run the stone structure on the lawn was "still there since 11:05" at 16:56, although nobody flew for five and a half hours. The runner now closes everything when no picture came for 5 minutes. Morning alerts are identical, the evening cases were made in a separate run and are not affected.
- **Bug in my own tooling:** a waiting command matched its own name and never ended.
- **Live:** version with Ask and Try it is online. Without a key on Vercel, Ask answers with matching pictures; typed frames work without AI.

## Whole day online (Sunday 27 December, evening)
- The site now shows the evening too, with the Proof page, the strip "this spot through the day" and the replay.
- **Not finished, and shown as such:** 5 evening alerts miss one of their three checks because the free daily limit ran out (6 checks in all, one is a case without a site alert). They count as "can't tell" on the Today page and are left out of the test numbers.
- **Decision:** the missing checks run with the same model and the same frozen instructions once the limit resets. Another model would be free tonight, but then the test would mix two models.
- Saved answers and live Ask may use other Gemini models. They are not part of the test.
- **Found in the browser check:** the replay clock text was overwritten when the timeline was redrawn, and the page was 20 px too wide on a tablet. Both fixed.
- **Free AI limits, evening:** three keys from the user all share one Google project, so they share one daily limit. 3.5 Flash and 3.6 Flash stopped after a few calls too. 4 Hydrogen works but takes one to two and a half minutes per call; it writes the summary and the saved answers.
- **Lost time:** the Mac went to sleep on battery from about 18:35 to 19:05 and froze the running jobs.
- **Report draft** (`docs/report/`): facts and numbers prepared by Claude Code, test numbers read from `eval/results.json`. Four places are left for the user's own words. **Video notes** in `docs/video-notes.md`.
- **21:15 · Key stored in Vercel** as a hidden secret. The free limit seems to let a call through now and then: live Ask answered some questions in about 4 seconds while other calls were refused.
- **First live answers, one good, one weak.** "Was anyone at the entrance at 14:00?" gave the right "can't tell" with the gap 11:21 to 16:56. "Who was working in the bus pull-in?" said it cannot be determined, although pictures show people in vests. **Cause:** the search gave the AI only the first 12 pictures, all from 10:48, before the crew came. Now the 12 are spread over the whole time.
- **My mistake:** a third backup model made one question take more than 55 seconds. Removed; all models together now share one 45-second budget, then the page shows matching pictures. Both faults have a test. Ask is not part of the frozen evening test.
- **Saved answer for 14:00:** copied word for word from the real answer the live site gave at 21:17 (Gemini 3.5 Flash-Lite), not written by hand.
- **Report finished** with the user's own answers in four places. **Decision by the user: record and submit tonight**, with the 5 unfinished evening cases stated openly. The numbers stay as they are.
- **Clearer page (asked for by the user):** one line says what the product does, four numbers show what happened to the alerts, three example buttons, a legend under the picture, and each alert reads "the rule said, the AI says, what to do". No data or AI result changed.

## Night of 27 to 28 December: check before the video

- **All pages clicked through on the live site** by a script in a real browser: 46 alerts, search, ask, typed frames, proof, replay, phone width. Everything worked, except that a request hung a few times and the page then waited for ever. 151 later requests did not repeat it, so the cause is not proven; it looks like short network drops on this laptop. **Change:** the page now stops a hanging request after 6 seconds and sends it once more.
- **"What objects were in the video?"** gave only matching pictures when the free AI limit was used up. Now code counts the answer from the index and says that the AI is resting. The same for "What did you stop today, and why?".
- **Saved answer for "Who was working in the bus pull-in?":** copied word for word from a real live answer (28 December, shortly after midnight). The suggested question about the grass was taken off the page until it has a real answer.

## 28 December: the six open checks

- **User decision: finish them with Claude** on the user's own Anthropic key, instead of waiting for Gemini's free limit. This changes the decision of 27 December to keep one model, so the page, the report and the README say it.
- **How:** `eval/claude_check.py` translates the calls. The frozen instructions, tools and limits in `guard/look.py` did not change. The live version was fetched back from the host, and every file matched it.
- **Result:** 6 checks by Claude Opus 5.6, $0.36, none failed. Five alerts are now stopped with three of three. N45 is "can't tell", because two checks said "send" and one said "stop". Evening test: 16 of 20 false alarms stopped, 3 can't tell, 1 sent.
- **Weak points:** the first two answers were known before these runs, and Claude also proposed the labels.
- **Checked by eye** (Claude Code): the pictures show what the six answers say.
- **The first messages were replaced** at the top of this log with a summary, at the user's wish. The exact words are in the git history.
- **The idea as a prompt:** the Proof page also shows the idea in the user's own words, written on 28 December after the build. It is not one of the original messages, and the page says so.

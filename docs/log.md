# The story so far (26 December, copied from the plan)

Everything here really happened. The report and the video may use it.

**The user's own prompts, word for word:**

1. "yes understand everything deeply and get back to me what you understood"
2. "bro this is very important I have to get this job so we have to build the best thing understood do research and get back to me what the company wants reesearch about the company and see the review of the people who have submitted the assignment and got hired"
3. "now in simple language explain me waht they have said in this" *(the assignment PDF)*
4. "and what you think we should that will help me qualify this round easily"
5. "1.today 5 pm ist 2.we can use anthropic I have 5$ credit in that 3.You only give me the best idea"
6. "create a excrutitating detailed plan if I put that in any random chat of claude code it should know everything you know and what to build exactly end to end prod level so I can qualify in the assesment"
7. The four working rules in section 1.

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

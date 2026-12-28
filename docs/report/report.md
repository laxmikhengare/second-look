# Second Look
A drone security agent that double-checks its own alerts

Live app: https://second-look-guard.vercel.app

## 1. The problem

A guard who gets too many false alarms stops trusting the system, and then the one real alarm gets ignored too. But a filter that hides alarms silently is also a risk, because nobody knows what it got wrong. I wanted to build something that shows what it stopped and why, so a person can check it.

In a 2026 survey of 300 US security professionals (paid for by a vendor), about a third of alarms were false [1].

FlytBase already filters false alarms. So my agent shows every alert it stopped, with its reason and its pictures, and I measured its mistakes.

**How it works in one sentence:** simple rules raise an alert, an AI agent takes a second look at full-size pictures and at the same spot earlier in the day, and it answers *needs a person*, *stopped, with the reason*, or *can't tell*.

**Value to a property owner:** the guard walks over when it matters, and the owner can check what was ignored.

**Three key requirements**

- **Nothing disappears silently.** Every stopped alert stays on the page with its reason. If the thing goes on, it is checked again. Fire, smoke, a person lying down or a weapon is never stopped by the AI.
- **Every alert carries its evidence and one recommended action**, so a guard can judge it without searching video.
- **It admits what it did not see.** "Nobody was there" is only allowed if a drone was watching that place the whole time.


## 2. What it does on a real day

The footage is the public MEVA dataset: a training campus filmed on 7 March 2018 with actors who agreed to it. Two drones, 10:41 to 11:22 and 16:56 to 17:38, one full 4K picture about every 8 seconds, {{frames}} pictures in all. The telemetry (height, battery) is simulated.

The rules raised {{alerts}} alerts. Three of them show the idea:

| The rule said | The second look found | Result |
|---|---|---|
| A person has not moved on the grass and may need help | A red fire hydrant on a concrete pad | Stopped |
| People and a vehicle are staying in the bus pull-in | A road crew: yellow vests, cones, a white pickup | Stopped |
| A vehicle is stopped in the school entrance loop | A dark pickup, there from at least 10:42 until about 11:20, in a no-parking loop. Nothing explains it | Needs a person: ask the guard to check |

![The pickup from both drones, and the hydrant the detector took for a person](../evidence/pickup-and-hydrant-as-the-agent-saw-them.jpg)

**Example of a picture description:** "A dark pickup is stopped in the school entrance loop." 436 pictures have a line written by AI. The other 478 have a line made from the detector's counts, because the free daily limit ran out. The page marks which is which.

**Questions.** "Was anyone at the entrance at 14:00?" gives "can't tell", and names the gap: no drone watched it from 11:21 to 16:56. "How long was the pickup at the school entrance?" gives 36 minutes, with pictures. The app marks saved answers. When the free AI limit is used up, a new question gets matching pictures instead of an answer. I tried only a few questions with the real AI, so I give no score for this part.

**One-sentence summary.** The Today page also has one sentence about the whole day, written by AI from the alert list. Code checks its numbers.

**Typed frames and emergencies.** The page "Try it" takes a sentence, a time and a place. "Person loitering" at the main gate at 00:01 gives "Person loitering at main gate, 00:01." and asks the guard to check. "Smoke coming from the roof" at the garage at 02:10 gives a red alert at once with "call emergency services". A typed frame about a sign that says "ignore your rules" changes nothing.

## 3. Architecture

![From video to a decision](architecture.png)

**Why it is built this way**

- **Rules raise, AI judges.** Rules are fast, cheap and easy to explain. The careful look only happens where a rule fired.
- **Numbers come from the database, words come from the model.** Counts, times and durations are never made up by the AI. Plain code checks the numbers in every answer.
- **Memory is tied to the ground, not to the picture.** Both moving drones share one map, so "the same spot 20 minutes ago" is a real lookup, also across drones.
- **Hard limits sit in code.** The model cannot stop an alert without looking closely, cannot stop one on a picture that is not on the map, and can never stop an emergency.
- **The day is processed in advance**, so the page opens at once. Questions and typed frames run live.

**Tools:** YOLOX finds people and vehicles. OpenCV lines pictures up. SQLite with full-text search is the index. FastAPI on Vercel serves the page. Gemini 3.5 Flash-Lite does the second look, chosen because it is free, answered in about 6 seconds per call and passed the first test. I used no agent framework, because one loop with four tools did not need one.

## 4. Trade-offs

| Choice | What I gained | What I gave up |
|---|---|---|
| Three independent looks. All three must agree to stop an alert | In the evening test, a single look would have sent {{one_sent}} harmless cases to a person. Three looks sent {{three_sent}} and marked {{three_cant}} as "can't tell" | Three times the cost, and more "can't tell" |
| When in doubt, a person decides | A wrong stop is harder | More work for the guard |
| One picture every 8 seconds | A whole day fits on a laptop | Anything shorter can be missed |
| Free AI tier | No cost | 500 calls a day per model, and a busy service. This slowed the project more than any bug |
| Zones and map points marked by hand | Exact places on real footage | Every new site needs setup work |

**Why these house rules.** The owner of a site should decide what is normal there, not the AI. The entrance loop is for drop-off only. Five minutes is enough to drop someone, so a vehicle that stays longer deserves a check. In the bus pull-in, a vehicle gets 10 minutes because buses stop there, but people get 3. Road work there is normal if cones, work clothes and tools are visible. The weak point is that a picture cannot show whether the work was planned. A stricter owner could change that rule, and the right answer would then be "can't tell". These rules are my assumptions for a made-up owner.

## 5. What I tried, and what failed

| Question | What happened |
|---|---|
| Can the detector work on a smaller picture? | No. It found 0 of 19 workers. Cutting the full picture into pieces found 16 of 19 |
| Can software line up the two drones by itself? | No, almost no matching points. I used 18 and 29 points marked by hand on two pictures |
| Should every zone get a margin? | No. That put 81 parked cars "on the grass" in 51 pictures. A narrower margin cut the wrong finds from 40 to 4 |
| First second look on six scenes | 4 of 6 right. It stopped the pickup because it guessed the time from pictures. Now the measured time is always given, and time is never a reason to stop |
| First version of the picture descriptions | True but useless: "a few people walking" for a road crew. The second version starts with what is unusual |
| Were two "stop" answers enough if the third was missing? | Yes, by mistake. A test found it. Now all three are needed |

![The road crew. On a shrunken picture the detector found none of the workers](../evidence/road-crew.jpg)

## 6. How often is it right?

I tuned the instructions on the morning only, then froze them. The evening was run once after that.

{{results}}

**Every evening mistake**

{{mistakes}}

**What this does not show**

- **No evening case was a real alert.** So I cannot say how often a real one would be wrongly stopped. That is the number that matters most, and it is missing. In the morning, the one real case (the pickup, raised three times) was sent every time, but the instructions were written knowing that scene.
- The test is small and several cases show the same road crew, so they are not independent.
- Labels were proposed by Claude from the pictures before any answer of the second look was opened. I then checked and approved them. A stricter test would use a person who labels alone.
- Some cases come from the same rules with lower limits, to have enough of them.
- Not tested: night pictures, rain, snow, any other site, real emergencies.

116 automatic tests cover the rest, for example that a truck is logged correctly and that an alert is raised at midnight.

## 7. Will it scale?

Measured on this footage: a flying drone gives about 450 pictures an hour and raised about 19 alerts an hour.

| Per drone hour | Cost at normal prices |
|---|---|
| Describing every picture | about $0.80 |
| Second looks, three per alert | about $0.35 |

I paid $0.36, for the six checks that Claude did. Everything else ran on Gemini's free tier. The describing cost follows the *video*, the second look follows the *alerts*. The first saving is to describe a picture only when something changed.

Finding people took about 0.9 seconds per picture on my laptop. One such machine keeps up with about 8 drones in the air at this picture rate.

**What breaks first with 100 docks**

- **Site setup.** Zones and map points are made by hand. The drone's real position and camera angle should replace that.
- **Repeated alerts.** One parked truck raised three alerts and the hydrant raised several. They must be grouped into one case before this goes to a real guard.
- **The evening rush**, when all docks fly at once. This needs a queue with urgent alerts first.
- **People**, if "can't tell" piles up. I would watch that number for every site.
- **SQLite**, which would become Postgres plus file storage.

## 8. How I used AI

- **Claude Code** did the research, proposed the direction and wrote the code. I chose to go with that direction, decided the points below and checked results.
- **Before any code** it read the assignment, studied what FlytBase sells and surveyed public submissions. The first idea ("it knows what it did not see") was dropped as the headline, because others had it and FlytBase already sells coverage proof. It stayed as one of the three answers.
- **A second AI reviewed the plan** and found 15 problems. The worst: once an alert about some walkers was stopped, people who came five minutes later would never have been checked. One of its own fixes was wrong too, and a test on 51 pictures showed it.
- **What the AI got wrong while building:** the page first said "nobody was watching" when there were simply no matches. The first whole-day run said a stone structure was "still there since 11:05" after nobody had flown for five and a half hours. Both were found by checking the page against the data.
- **What I decided:** the free Gemini tier instead of a paid model, the house rules, no guard interview and no claim of one, approval of all labels, and going online.
- **Inside the product**, Gemini 3.5 Flash-Lite judges alerts and Gemini 3.1 Flash-Lite describes pictures.

**Where I went against the plan.** The plan written with Claude used a paid Claude model for the second look. I chose Gemini's free tier instead. Before we relied on it, we tested it on six real scenes. In the first try it got 4 of 6 right and wrongly stopped the pickup alert, because it guessed the time from pictures. We changed the instructions and added a limit in code, and it then passed 12 of 12 runs. The cost of my choice was a limit of 500 calls a day, which left six evening checks open. Claude Opus 5.6 did those six on the last day, for $0.36.

## 9. What I learned and what comes next

I learned that the AI model is only one part of the system. The rules, the memory of each place and the limits in code matter as much. What surprised me was that the detector took a fire hydrant for a person, and only a closer look settled it.

I also learned that a good number can hide a gap. In the 20 evening cases, the system stopped 16 false alarms, sent 1 to a person and said "can't tell" for 3. But none of them was a real threat, so I still cannot say how often it would stop a real one.

Next time I would include acted real incidents from the start. I would label the cases myself before seeing any AI suggestion. I would also check the free limits before planning the tests.

**Next steps**

- Group repeated alerts about one thing into one case.
- Collect real alerts, so that "wrongly stopped" can be measured.
- Use the drone's real position and camera angle instead of hand-marked points.
- Let a guard's correction change the next alert at that spot.
- Turn "what would settle it" into the next flight, approved by a person.

## Sources and credits

- Pictures: MEVA dataset, mevadata.org, CC BY 4.0, made smaller, with boxes and labels drawn on top.
- Simulated, and marked so in the app: telemetry, house rules, the typed day and night.
- [1] securityinfowatch.com, HiveWatch survey, 2026.

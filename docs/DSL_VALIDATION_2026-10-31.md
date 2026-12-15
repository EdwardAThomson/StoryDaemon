# DSL Validation, 2026-10-31: Skeletons, Sectioned Writing, Contracts on gpt-5.6-luna

**Status:** complete for the Luna half of the plan; the Terra half was cancelled on purpose (section 7). Sectioned writing was re-examined and re-run on 2026-11-01 (section 5b).
**Code:** branch `claude/project-thread-oqxwxt`, from PR #22's branch (the Luna fixes). Harness in `experiments/dsl_validation/`, raw judge outputs in `experiments/dsl_validation/results/`. The novels themselves are under the gitignored `work/dsl/`.
**Cost:** $2.25 of writing, $2.35 on the first judge, $0.75 on the second. About $5.35 in all. The 2026-11-01 sectioned work added about $3.40 (two writing runs and their judging).
**Plan:** the Claude Doc "StoryDaemon DSL validation plan" (project thread), which also holds the judge v2 rubric.

## 1. The one-paragraph version

The scene skeleton does what it claims. Judged against the register it is meant to produce, skeleton scenes score 3.0 to 3.4 out of 5 where unguided Luna scores 2.0 on every scene and corpus chapters score 4.25. Craft scores barely move between arms. The remaining gap is a single prompt rule, one speaker per DIALOGUE item, holding on one premise (98%) and not the other (77%). Sectioned writing, after a diagnosis and three fixes on 2026-11-01 (section 5b), writes clean joins, carries a chain of events, matches single-shot on register fit and economy, and lands on the masters' paragraph-length distribution where single-shot runs short and fragmented; it is still behind on subtext and pace, so it stays off by default. Contracts ran 58 checks and failed none, so they constrained nothing. And the first judge we used was asked the wrong question: with no target it rated by modern taste and preferred unguided 29 to 3, a number that says nothing about the DSL. The second judge, which knows the target, reverses it.

## 2. Setup

- One writer model for every role: `openrouter:openai/gpt-5.6-luna` (1.5¢ a tick). Every default on, plus the switch under test.
- Two premises: the 1871 survey brig Alcyone (the July premise, so results compare) and the ore hauler thriller from the model comparison.
- Experiment 1, skeletons: `enable_scene_skeleton` off vs on, 8 ticks per cell, 32 scenes.
- Experiment 2, sectioned writing: `scene_length_preset: masters`, skeleton on in both, single-shot vs `subblock_generation`, 6 ticks per cell. Run twice: before and after the fix in section 6.
- Experiment 3, contracts: plot-first on in both, `use_contracts` off vs on, 15 ticks per cell.
- 14 cells, 118 ticks, 118 completed, none failed.
- Cost was logged per call from OpenRouter's `usage.cost` (`run_cell.py`).

## 3. The two judges

**Judge v1** (`judge.py`): Sonnet 5.5 shown two matched scenes and asked which is better on "prose quality, scene craft, dialogue, and how well paragraphing serves the reading", both orders. It preferred unguided over skeleton 29 to 3 (15 of 16 pairs consistent across orders), and single-shot over sectioned 24 to 0. Its reasons named the same faults every time: dialogue packed into dense paragraphs, exposition dumps, against the short modern paragraphs of the unguided arm. With both scenes mechanically re-paragraphed into equal groups of sentences so the judge could not see paragraphing, unguided still won, 20 to 12.

Why that number is not a verdict: the skeleton exists to move the writer from its native modern register to the masters' register (`SLICE4_SCENE_SKELETON_RESULTS.md` section 5 said exactly this in July). A judge with no target scores against its own taste, and its taste is modern. Judging a Victorian page blind by today's standard marks it down for being Victorian.

**Judge v2** (`judge_v2.py`) scores each scene alone, with the target stated first, in three parts. Register fit, 1 to 5 with anchors, plus the worst lapse quoted and classed as fragmented, packed, exposition or none. Five craft scores that ignore paragraph style: movement, voices, subtext, economy, grounding. Plan adherence for skeleton scenes: mode match per paragraph (a Haiku labelling pass), one speaker per DIALOGUE item (quote spans, Python) and words in the mode's measured range (Python). The rubric is in the plan doc.

Calibration: one chapter each from Pride and Prejudice, Jane Eyre, The Moonstone and Lord Jim (all in the 21-book corpus) scored 4, 5, 4, 4 on register fit, and the unguided Luna scenes scored 2, so the judge reads the dial. Two caveats. The judge recognised the authors, so the corpus scores may owe something to recognition; it cannot recognise generated scenes, so the arm comparison is unaffected, but the calibration is weaker than it looks. And its "lapses" on the corpus are things the masters do (Miss Bingley's long speech, a run of one-word exchanges in Collins), so 4 is the realistic ceiling for a scene.

The judge has a spend cap, a call cap, clean Ctrl-C, a per-call cache and resume, exercised with a fake judge before any real call.

## 4. Experiment 1: scene skeletons

### Register fit (judge v2, 1 to 5)

| cell | mean | scores | lapses |
|---|---:|---|---|
| corpus chapters (4) | 4.25 | 4 4 4 5 | packed 2, fragmented 1, none 1 |
| Alcyone, skeleton off | 2.00 | 2 2 2 2 2 2 2 2 | fragmented 8 |
| Alcyone, skeleton on | 3.00 | 2 4 3 4 2 2 3 4 | packed 5, exposition 3 |
| ore hauler, skeleton off | 2.00 | 2 2 2 2 2 2 2 2 | fragmented 8 |
| ore hauler, skeleton on | 3.38 | 4 3 4 4 3 3 3 3 | packed 3, exposition 3, fragmented 2 |

Every unguided scene is a 2 for the same reason, fragmentation: 135 paragraphs of 13 words per scene, dialogue paragraphs of 7 words. The skeleton halves the gap to the corpus. Its lapses are the two things the plan is supposed to prevent, packed dialogue and standalone exposition, which is where the next work is.

### Craft (judge v2, 1 to 5)

| cell | movement | voices | subtext | economy | grounding |
|---|---:|---:|---:|---:|---:|
| corpus chapters | 4.25 | 4.50 | 3.75 | 3.00 | 3.75 |
| Alcyone, off | 4.00 | 2.62 | 3.62 | 2.75 | 4.25 |
| Alcyone, on | 3.75 | 2.12 | 2.50 | 2.50 | 3.88 |
| ore hauler, off | 3.50 | 2.00 | 2.12 | 2.38 | 3.75 |
| ore hauler, on | 3.25 | 2.00 | 2.25 | 2.25 | 3.50 |

Both arms sit in the same band. Skeleton scenes run a little lower on subtext and economy (the skeleton's talk is more on the nose, which v1 also said), and both arms are far below the corpus on voices (2 against 4.5), which is a Luna trait and not a DSL effect. Register moved by 1 to 1.4 points for a craft cost of about 0.3.

### Plan adherence (the mechanism)

| cell | mode match | words in range | one speaker per DIALOGUE item | marker compliance |
|---|---:|---:|---:|---:|
| Alcyone, on | 0.82 | 0.83 | **0.77** | 6 of 8 |
| ore hauler, on | 0.89 | 0.88 | 0.98 | 6 of 8 |

Same prompt, same rules, two premises: the one-turn rule holds on the ore hauler and fails on Alcyone, where 20 dialogue paragraphs hold three or more quoted speeches (a quote-span count: `quote_spans >= 3`). That is the whole of the Alcyone register gap. The September dialogue fix (one turn per item, per-item word ranges) therefore works in principle and is not yet reliable. Word ranges miss mostly on DIALOGUE, in both directions.

### Structure and surface

Paragraph size moved from 13 words (off) to 49 to 57 (on), against the corpus's 59.8 mean, and this time without the July overshoot to 101. Scene length fell from 1,760 to 1,880 words (off, 25 to 35% over the 1,400 target) to 1,220 to 1,510 (on). Skeleton scenes cost 15% less per tick.

### Selective tension revision (read from these runs)

The whole-scene rewrite fired on 4 of 16 unguided scenes and moved the shared-judge tension by 1 to 2 points each time; the selective revision fired on 1 of 16 skeleton scenes and moved it by 1. Too few events to say more than that it fires rarely and does no visible harm to compliance.

## 5. Experiment 2: sectioned writing

| cell | words per scene | sectioned | cost per scene | length cut-offs |
|---|---:|---:|---:|---:|
| Alcyone, single-shot | 2,626 | 0 of 6 | 1.6¢ | 0 |
| Alcyone, sectioned (fixed) | 3,205 | 6 of 6 | 3.1¢ | 8 |
| ore hauler, single-shot | 2,714 | 0 of 6 | 1.8¢ | 3 |
| ore hauler, sectioned (fixed) | 2,971 | 6 of 6 | 3.2¢ | 8 |

It reaches the masters' chapter length (3,165 median) where single-shot lands 15% short, at twice the cost. Judge v1 preferred single-shot 24 to 0, and the seam judge (300 words either side of each join, versus windows with no join from the single-shot arm) detected a join 7 times in 52 against 1 in 50, with continuity 3.37 against 3.75. The sectioned scenes also carried stray `[11]`-style plan markers in the prose until the fix in section 6. Register fit was not re-scored for this experiment. Verdict: leave it off. The chapter-length case it was built for is real, but this is not yet the way to get there.

## 5b. Sectioned writing, second pass (2026-11-01)

Ed asked that the loss be diagnosed rather than filed. Reading the judge's reasons, the plans and the scenes, and measuring repetition directly (no spend), the fault was neither seams nor literal repetition: the sectioned chapters performed one event five times. Section 1 landed the whole intention by paragraph ten and sections 2 to 5 re-measured and re-explained it. Three causes, each fixed on the branch:

1. **The planner never named a key change.** The multi-stage tactical plan had no `key_change` field, so every plan in every arm, single-shot included, handed the writer a blank "KEY CHANGE" line. The plan now asks for one and says what counts (something done, decided, lost, refused or acted on; a question left hanging is not one).
2. **Section jobs were procedural steps.** Given no key change, the per-section planning call split the intention into align, establish, reconstruct, compare. Jobs are now events, the first job is barred from the intention's reveal, and the planner is told to invent a complication rather than stretch one event across sections (`agent/section_plan.py`).
3. **Every section saw the whole intention.** Early sections now see only their own job and the jobs done; the final section sees everything and is told to land the key change (`generation.subblock_hide_ending`, default on, only when the jobs were planned).

Re-run: same settings, 6 chapters per premise, Luna, $0.91 including judging. Judge v2, mean of 6:

| | single-shot | sectioned, old jobs | sectioned, fixed |
|---|---|---|---|
| Register fit (Alcyone / ore hauler) | 3.33 / 3.00 | 2.83 / 3.17 | 3.33 / 3.00 |
| Movement | 4.00 / 3.50 | 3.17 / 3.00 | 3.17 / 3.17 |
| Voices | 2.33 / 2.17 | 2.00 / 2.00 | 2.00 / 2.00 |
| Subtext | 2.83 / 2.33 | 2.33 / 1.33 | 2.17 / 1.50 |
| Economy | 2.00 / 2.00 | 1.67 / 1.50 | 2.00 / 1.83 |
| Grounding | 3.83 / 3.17 | 3.67 / 3.17 | 3.83 / 2.83 |
| Seams detected | 1/24, 0/23 (controls) | 1/22, 1/29 | 3/22, 0/23 |

The judge's reasons no longer mention circling; every new chapter is credited with a chain of events ("escalates from a read-only trace to a dormant relay, then a load shed, then packets showing demands"). Register fit and economy are level with single-shot. Movement and subtext remain behind by 0.3 to 0.8; with six chapters per arm, gaps under about 0.3 are noise. Voices (2.0 everywhere) and restatement within a passage are faults of both arms, so they are the writer model's habits, not sectioning's.

**What sectioning is for.** The code's 2026-09-11 comments say chapter length. The actual purpose is control over story structure and paragraphs at least as long and as good as the masterworks without uncontrolled overshoot. Measured against the four fetched masters chapters:

| | masters | single-shot | sectioned, fixed | sectioned, old |
|---|---|---|---|---|
| Median paragraph, words | 29 | 21 / 14 | 37 / 35 | 37 / 39 |
| Mean paragraph, words | 57 | 49 / 39 | 57 / 59 | 64 / 58 |
| Paragraphs under 15 words | 25% | 40% / 51% | 24% / 20% | 20% / 22% |
| Paragraphs over 120 words | 13% | 13% / 8% | 14% / 15% | 18% / 12% |
| Paragraphs over 200 words | 4.0% | 1.9% / 1.2% | 3.4% / 1.9% | 6.0% / 3.9% |

Sectioned with the fixes lands on the masters' distribution; single-shot runs short and fragmented; the old sectioned run overshot on the longest paragraphs and the fixes brought it back. Unguided writing had a median paragraph of 8 words.

Verdict: sectioned now does the structural job it was built for. Its cost is some subtext and pace. It stays off by default until those are worked on. Caveat: the single-shot arm was written before the planner named a key change, so it had the weaker plan; a fair comparison needs that arm re-run on one premise (about 30 cents).

**Fix 1 check (2026-11-02, PR #30, `generation.subblock_event_rules`).** Each planned section was also told how to deliver its event (through action and speech, early, each thing said once). Alcyone, 6 chapters, 36 cents with judging: register fit 3.33 (unchanged), movement 3.17 (unchanged), subtext 2.0 (was 2.17), economy 2.0 (unchanged), voices 2.0. The judge's reasons still say "restated many times" and name duplicated lines. Seams 6 of 26 against 1 of 25 for the control, worse than the 3 of 22 before. Paragraph shape still on the masters' distribution (median 33, 20% under 15 words). One of the six chapters fell back to position jobs. A negative result: three more prompt rules moved nothing the judge can see, which matches what the fork experiment found for tension. Restatement and subtext need a gauge and a code-side fix, not wording.

## 5c. Model check: the same skeleton arm on a stronger writer (2026-11-03)

Section 4 established that skeletons move register fit on gpt-5.6-luna and move no craft mark. Ed's reading was that the remaining gap is the model's, not the method's: Luna writes in a modern register and fills a LORE slot with a block of history where a master would put the history in someone's mouth. The test is the same six-scene skeleton arm on a stronger writer, judged by the same register-anchored judge v2, with a Luna control re-run on the current code so the comparison is like for like. Cells `m1-opus55-alcyone-on` (`openrouter:anthropic/claude-opus-5.5`) and `m1-luna-alcyone-on`, Alcyone, skeleton on, house scene targets.

| | Luna, old arm (8) | Luna control (6) | **Opus 5.5 (6)** | masters (4) |
|---|---|---|---|---|
| Register fit | 3.00 | 3.17 | **3.83** | 4.25 |
| Movement | 3.75 | 3.67 | **4.17** | 4.25 |
| Voices | 2.12 | 2.33 | **3.50** | 4.50 |
| Subtext | 2.50 | 2.83 | **4.83** | 3.75 |
| Economy | 2.50 | 2.33 | **3.00** | 3.00 |
| Grounding | 3.88 | 3.50 | **4.83** | 3.75 |
| Worst lapses | packed 5, exposition 3 | packed 4 | exposition 3, fragmented 2, packed 1 | packed 2, fragmented 1 |
| One speaker per DIALOGUE item | 0.77 | 0.69 | **0.92** | |
| Mode match / words in range | 0.82 / 0.83 | 0.84 / 0.84 | 0.75 / 0.80 | |
| Median paragraph, words | 31 | 42 | 44 | 29 |
| Paragraphs under 15 words | 36% | 29% | 22% | 25% |
| Words per scene | 1,512 | 1,459 | 1,579 | |
| Cost per scene | 1.3¢ | 1.2¢ | 36¢ | |

Reading. On Opus the skeleton reaches the technique it only outlined on Luna: register fit is within half a point of the masters chapters, subtext and grounding score above them, economy is level, and the one-speaker rule holds at 0.92 without being enforced in code. The judge's recurring note on Opus is that history is "woven into perception and action"; its remaining lapse is the same single standalone exposition paragraph per scene. Voices rose from 2.1 to 3.5 and is the one mark still a full point short of the masters. The Luna control reproduces the old Luna arm within noise on every mark, so the code changes since (key change, names fix) did not move Luna. Six scenes per cell: the register series are [4,4,3,4,4,4] and [2,2,4,4,4,3], so the register difference is clear and the craft differences on subtext, grounding and voices are larger than scene-to-scene spread; economy and movement are within it.

So the DSL is doing its job and the writer model is the lever. The gap the structural layer cannot close on Luna closes on a model that can carry technique; the next quality question is voices, on Opus, with a gauge first. Opus costs roughly 30x Luna per scene.

Names. The PR #32 hygiene held on Opus (zero foundation-name mentions in six scenes; the quartermaster's record was authored as "the intention refers to him as Yusuf" and the cleaner flagged it). Luna leaked once anyway: scene 2 used "Yusuf" 19 times for a quartermaster the planner named in its intention but never created, so no record existed for the cleaner to clean. The gauge caught it, which is what it is for; it does not yet run on tick 0, and the leak path it exposes is the planner writing a premise name into the intention without a `character.generate` call. Both runs also wrote a male-named protagonist as "she", because the archetype still reads "her missing brother": the test foundations should describe people by role.

## 5d. Two newer OpenAI writers on the same setup (2026-12-15)

The 5c test repeated on two OpenAI models released since, to see where they sit beside Luna and Opus 5.5. To keep it like for like, the runs used the code of 5c itself (commit `2eade2e`, checked out in a worktree), not the current code: the same `run_cell.py` command with only `--model` changed, Alcyone, six ticks, skeleton on, house scene targets, the model doing every job (planner, writer, extractors) at its default reasoning setting. Cells `m2-astra63-alcyone-on` (`openrouter:openai/gpt-6.3-astra`, released 2026-12-11) and `m2-sol62-alcyone-on` (`openrouter:openai/gpt-6.2-sol`; there was no 6.3 Sol). No call on either model was cut off. Same judge v2. The four masters chapters were re-scored in the same run and came out within 0.25 of their 5c scores on every mark, so the judge has not drifted.

| | Luna control (6) | Opus 5.5 (6) | **GPT-6.3 Astra (6)** | **GPT-6.2 Sol (6)** | masters (4) |
|---|---|---|---|---|---|
| Register fit | 3.17 | 3.83 | **4.00** | **4.00** | 4.25 |
| Movement | 3.67 | 4.17 | **4.00** | **3.67** | 4.25 |
| Voices | 2.33 | 3.50 | **3.50** | **2.50** | 4.50 |
| Subtext | 2.83 | 4.83 | **3.67** | **3.17** | 3.75 |
| Economy | 2.33 | 3.00 | **3.00** | **3.00** | 3.00 |
| Grounding | 3.50 | 4.83 | **4.83** | **4.67** | 3.75 |
| Worst lapses | packed 4 | exposition 3, fragmented 2, packed 1 | exposition 3, fragmented 2, packed 1 | fragmented 4, exposition 2 | packed 2, fragmented 1 |
| One speaker per DIALOGUE item | 0.69 | 0.92 | **1.00** | **0.93** | |
| Mode match / words in range | 0.84 / 0.84 | 0.75 / 0.80 | **0.95 / 0.89** | **0.95 / 0.89** | |
| Median paragraph, words | 42 | 44 | **51** | **41** | 29 |
| Paragraphs under 15 words | 29% | 22% | **17%** | **18%** | 25% |
| Words per scene | 1,459 | 1,579 | **~1,450** | **~1,420** | |
| Cost per scene (whole tick) | 1.2¢ | 36¢ | **37¢** | **8¢** | |

Per-scene series: Astra subtext [4,3,4,2,5,4], voices [4,4,3,3,3,4]; Sol subtext [4,2,2,4,4,3], voices [3,2,2,3,3,2]. With six scenes, differences under about half a point are within scene-to-scene spread.

Reading. Astra lands level with Opus 5.5 on register, voices, economy and grounding at the same price per scene, and below it on subtext (3.67 against 4.83). Read by hand, it has the most distinct period voice of the four writers, playful and full of comic physical detail, and it follows the paragraph plan most closely (every dialogue paragraph one speaker, 95% of paragraphs the planned kind). Its story wandered: by scene 2 it had gone ashore to borrow a preserved skate from a limekiln weigher, and the brother's trail survived only as a question about an old cart-road survey. Sol sits between Luna and the two expensive models: register as good as Astra's, grounding nearly as good, but flat voices and thin subtext, close and procedural prose about soundings and landmarks. At 8¢ a scene it is the cheapest writer tested here that reaches register 4. Neither model reached the premise's lost expedition in six scenes.

Names. On this older code Sol's prose used the premise's "Elena" and "Yusuf" in five of six scenes with no record behind them (up to 26 mentions a scene), the same leak as Luna in 5c; Astra used none of the premise's names. Both models' scenes also carried one to four other unminted names a scene by the names gauge (Astra's fisherman named a bay "the Milk Pans"; this code version only counts them). Both wrote the male-named protagonist as "she", from the archetype's "her missing brother", as in 5c. On the current code the prose name hold (step 7.7) would repair or refuse the first, and the second is a fault of this test foundation, which still names people.

Spend: $2.72 for the twelve ticks, $0.30 for judging.

## 6. Two bugs fixed on the way

Both in `writer.py:_write_in_sections`, both found by the fallback printing to the console as designed:

1. **Empty section on a reasoning model.** Luna spent a section's whole token ceiling on reasoning and returned nothing with `finish_reason == "length"`. The retry reused the same budget, reproduced it, and the fallback threw away every section already written. The retry now doubles the budget when the empty response was cut off (the planner's existing rule). 15 of 67 Luna sections stopped on length.
2. **Markers leaking at the joins.** A section cut off mid-sentence was joined inline to the next, whose opening `[n]` marker then sat mid-paragraph where the line-anchored stripper could not see it. A cut-off section is now trimmed to its last whole sentence and every section starts a new paragraph; `sections_trimmed` is recorded on the scene.

Tests: `tests/unit/test_sectioned_writing.py` (25).

## 7. Experiment 3: contracts

| cell | beats | completed | pending | postconditions checked | failed | premise event staged |
|---|---:|---:|---:|---:|---:|---|
| Alcyone, off | 14 | 13 | 1 | 0 | 0 | no |
| Alcyone, on | 14 | 13 | 1 | 32 | 0 | yes (scene 10: a Meridian signal cloth) |
| ore hauler, off | 18 | 13 | 5 | 0 | 0 | no |
| ore hauler, on | 17 | 13 | 4 | 26 | 0 | no |

Fifty-eight postconditions, zero failures, so the contracts never constrained anything: the authored checks were `char_in_prose` on the beat's characters and `tension_at_most 6`, which a scene passes by existing. No beat wedged (the July failure), and completion was identical with and without. The premise-event gauge (one judge call over the scene summaries: did the premise's key event happen on the page?) fired in 1 of 4 plot-first cells and 0 of 10 reactive cells; the captain's murder in the ore hauler premise never happened in any of 7 ore hauler runs. Verdict: nothing learned about contracts either way; the authored vocabulary is too easy, and the thing worth checking (did the event occur) is the `event_occurs` judge Slice 3 proposes.

## 8. What was stopped, and why

The plan had a Terra arm (about $13). It was cancelled when the v1 results came in, on the rule that a failing result is not rescued by scaling it up. That turned out right for the wrong reason: the result was not failing, the judge was. The Terra question (does the DSL help a strong writer as well as a cheap one) is still open and still worth about $13 when wanted. The judge v2 run was approved in two small steps, a 4-scene test for 8¢ and the calibration for 11¢, before the full 56¢.

## 9. Next steps, in order

1. Make the one-turn rule hold. It is honoured 98% on one premise and 77% on the other with the same prompt, so the fix is likely structural rather than wording: enforce it in code the way marker compliance is enforced (split a DIALOGUE paragraph at a speaker change, or reject and re-ask for that item), since prompt rules proved unreliable here exactly as they did for the markers in Gate B.
2. Standalone exposition is the other named lapse (6 of 16). The plan carries LORE items; check whether the lapses sit on them.
3. Sectioned writing (section 5b): subtext and pace in the sectioned chapters, then restatement and voice, which both arms share and which need their own gauges first. Re-run the single-shot arm with the new planner for a fair comparison.
4. Adopt judge v2 as the DSL's gauge going forward, and retire pairwise-preference judging without a stated target for any register question.
5. Terra, when the budget allows.

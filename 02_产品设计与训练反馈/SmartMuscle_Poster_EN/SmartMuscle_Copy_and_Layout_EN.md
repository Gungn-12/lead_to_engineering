# SmartMuscle

*A personal strength coach that checks what changes after each cue*

[A1 PDF](SmartMuscle_A1_EN.pdf) · [Preview](SmartMuscle_Preview_EN.png) · [Self-contained HTML](SmartMuscle_A1_EN.html)

## Layout

A1 portrait, 594 × 841 mm. Set two 278 mm columns with an 8 mm gutter and 15 mm side margins. Read each row from left to right. The teal column follows the lifter. The blue column explains the engineering. Keep the dark signal plot as the focal point for the offline results.

## 01 · From the first curl to the next set

**App concept** · Row 1, left column.

**Visual** — Three phone mockups show the target muscle, the eighth rep with an elbow cue, and a set review. Teal marks the upper arm. Orange bars flag forward swing.

**Poster copy**

When your elbow starts to drift, what should you change?

**Screen** · Target area Right arm / Seated curl 8 kg · 3 sets / View form & placement

Set up the exercise

Pick a muscle and watch a demo. Check electrode contact and use practice reps to set your range of motion.

**Screen** · Set 2 · Lifting 08 / 12 / Bring your elbow back

Follow one cue

The app matches your lift and lowering phases to the demo. If drift persists, it gives one short audio cue.

**Screen** · Set review Set 2 / 12 reps done / First drift Rep 7 / Next target 10 reps / Replay before & after

Review and adjust

Replay a flagged rep alongside the muscle signal. Rate the effort, then accept or edit the next target.

## 02 · System architecture

**Proposed design** · Row 1, right column.

**Visual** — Use four input boxes above six processing stages. Dashed boxes mark optional sources. The last row connects immediate feedback to the next session.

**Poster copy**

**Camera** · Joint trajectories and range of motion

**Armband** · Muscle activity, motion and stretch

**Watch** · Optional heart rate and activity data

**Equipment** · Optional load, force and travel data

↓ Match session, side and sensor site. Keep the original timestamps. ↓

**1 Synchronize**

Correct clock drift. Start a new segment after a dropout or repositioning.

**2 Check data**

Track joint visibility, electrode contact, sensor polarity and motion.

**3 Identify reps**

Match camera and band events, classify the exercise and split phases.

**4 Match reps**

Compare the same exercise, load, intended tempo and joint angles.

**5 Analyze**

Separate changes in range, speed and posture from local muscle signals.

**6 Test the cue**

Use the prior baseline, check the next reps, then update the profile.

↓ The app turns each analysis into timed feedback ↓

During a rep One cue → Between sets Replay → Next session Revised plan

## 03 · Which coaching cue works for you?

**Simulated example** · Row 2, left column.

**Visual** — Place the three cue styles next to a 12-rep bar chart. Plot the illustrative swing angles in degrees in this order — 3, 4, 3, 4, 5, 5, 10, 12, 5, 4, 10, 12. Highlight reps 9 and 10.

**Poster copy**

Forward swing increases on reps 7 and 8. The app then gives one cue.

**Quick correction** · “Bring your elbow back.”

**Movement instruction** · “Bend your elbow. Keep your upper arm at your side.”

**Mental image** · “Imagine holding a sheet of paper between arm and ribs.”

Mean swing · Reps 7–8 11° → Reps 9–10 4.5°

Did the cue help? Swing fell briefly, then returned on reps 11–12. Check for lost range or a backward lean. Ask the lifter what helped and test the cue again.

## 04 · Two sensors see a curl. Count it once.

**Fusion design** · Row 2, right column.

**Visual** — Use three side views of the curl, then list the rules for merging events, checking gaps and handling an obstructed view.

**Poster copy**

Start Lift Turn

The band tracks the upper arm. The side view adds the shoulder, elbow and wrist.

When does lowering begin?

The elbow angle reaches a minimum at the turn. The upper arm may barely move, so the band can miss it.

Merge only unique matches in time on the same side.

| Input | Decision |
| --- | --- |
| One event per sensor | Count once, then check range against the target. |
| Two curls, one event | Split only after release, a gap and a new lift. |
| Camera view blocked | Keep valid band counts. Mark range unknown. |

## 05 · Why change the next set to 10 reps?

**Illustrative plan** · Row 3, left column.

**Visual** — Highlight the seated row in the comparison table. Set the new rep target in a dark panel beside the reasons for the change.

**Poster copy**

Compare form at a similar load and tempo

Success requires full range and limited swing.

| Curl variation | Sets | On target / total | Median first drift | Muscle feel |
| --- | --- | --- | --- | --- |
| Standing | 6 | 42 / 60 | Rep 7 | 6 / 10 |
| Seated | 6 | 53 / 60 | Rep 10 | 8 / 10 |
| Wall-supported | 3 | 26 / 30 | Rep 9 | 7 / 10 |

**Set 3 · Seated curl**  
12 → 10 reps · 8 kg per hand · 90 s rest  
Lift for 1 s · Lower for 2 s

Why seated? Seated curls yielded 11 more on-target reps than standing curls. The wall variation has just three sets.

Why two fewer? Swing returned on reps 11–12. Hold load and tempo steady. Compare form over the first 10 reps of each set and check effort.

Median first drift includes only sets with drift. The lifter can edit or decline the plan.

## 06 · Compare reps at the same joint angles

**Design example** · Row 3, right column.

**Visual** — Mark 65°–145° within the 40°–160° baseline. The common span is 80° out of 120°. The table below uses a separate example of lowering speed.

**Poster copy**

Compare only the overlap

These curls share 66.7% of the baseline range. Match load and sensor site, then compare muscle activity and stretch separately during lifting and lowering.

| Lowering phase | Elbow travel | Time | Mean speed | What to check |
| --- | --- | --- | --- | --- |
| Baseline | 100° | 2.0 s | 50°/s | Usual tempo |
| Less travel | 60° | 1.2 s | 50°/s | Range of motion |
| Same travel | 100° | 1.2 s | 83.3°/s | Lowering speed |

Both reps took 0.8 s less. Only one was faster. Divide travel by time. Skip this check if tempo changed deliberately or a key frame is missing.

## 07 · What should the coach remember?

**Concept example** · Row 4, left column.

**Visual** — Give the three profiles equal widths. Put the example observations on a separate line so a self-rating cannot be confused with a sensor measurement.

**Poster copy**

A personal baseline for each muscle site, exercise and training session

**Muscle activity** · Track electrode contact, activation timing and frequency at each site.

**Movement quality** · Save load, range, tempo, first drift and useful cues for each variation.

**Recovery** · Link workload, rest and effort to performance in the next set.

**Lifting speed** · 100 → 78°/s 22% slower at the elbow

**EMG median frequency** · Trending down Check contact and posture

**Self-reported effort** · 8 / 10 Recorded after the set

Before changing rest time, ask whether the slower lift was intentional. Compare the first reps after usual and longer breaks across several sessions.

## 08 · How a stretch signal separates two curls

**Offline evaluation** · Row 4, right column.

**Visual** — Use SIM02, seated curl, set 3, reps 7–8. Plot EMG RMS, angular speed and stretch ADC readings from 252.9 to 258.7 s. The detector identifies a gap from 255.4 to 255.7 s. The model estimated a 0.30 s gap. The planned gap was 0.142 s.

**Poster copy**

SIM02 · Seated curl · Set 3. Each trace has its own scale. The shaded gap is a model estimate. Each side must retain at least 0.5 s of movement.

94 → 34 misses

Checking merged events for a gap in the stretch signal cut missed reps by 63.8% across the dataset.

| Detector | Misses | Extra | F1* |
| --- | --- | --- | --- |
| Stretch only | 81 | 0 | 96.25% |
| Three signals | 94 | 0 | 95.81% |
| With gap check | 34 | 0 | 98.42% |

Misses use onset alone. *F1 requires both ends within 0.5 s of planned times.

## 09 · From the sensor board to signal replay

**Bench test** · Row 5, left column.

**Visual** — Keep the photo of the WS63 board beside the component illustrations. The sample rates describe the channels. This test assessed serial transmission.

**Poster copy**

ADS1294 · Electrodes · ICM-20948 · Stretch sensor

| Channel | Sampling rate | Observation |
| --- | --- | --- |
| Surface EMG | 500 Hz | Local electrical activity |
| Inertial unit (IMU) | 100 Hz | Upper-arm motion and rhythm |
| Stretch (FLEX) | 50 Hz | Local deformation and release |

WS63 board → USB serial → app storage, replay and reports. 7,504 packets in 600 s, no checksum errors or sequence gaps. The stretch sensor was unplugged during this test.

## 10 · Signal quality and exercise recognition

**Offline evaluation** · Row 5, right column.

**Visual** — Show the labeled contact artifact from SIM02, seated curl, set 1, rep 3 at 42.256–42.488 s. The left test uses planned segments. The right test starts with automatically detected segments.

**Poster copy**

Is that spike a contact artifact?

| EMG features | Found | False alarms |
| --- | --- | --- |
| Amplitude only | 24 / 57 | 12 |
| + spectral and relative amplitude features | 52 / 57 | 4 |

Did we find and label each rep?

Joint F1 requires both boundaries and the correct exercise. The last step adds motion direction in four equal time windows per rep.

| Successive changes | Joint F1 |
| --- | --- |
| Detection + nine-axis features | 93.83% |
| + stretch gap check | 96.36% |
| + four-window features | 96.70% |

Orange marks an artifact. Flag the signal but keep the rep. The final classifier fixed 15 errors and added 4. Its gain needs further testing.

## Evaluation and credits

**Offline evaluation** · 20 IDs · 100 sessions · 300 sets · 3,173 planned reps · One ID held out per fold. Exercises included seated curls, bench presses, chest flyes, lateral raises and shoulder presses. 

**Evidence limits** · The workbook describes simulations. A later note describes recorded sessions. Timing labels follow a planned schedule. Coaching and camera examples are design concepts.

Project team / Zhang Shangmingzhu · Jin Yuxi · Huang Leran · Nie Xianzhu · Tai Zihang

SmartMuscle / Engineering Design

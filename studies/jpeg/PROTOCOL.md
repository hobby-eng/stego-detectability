# JPEG detectability protocol 3.9

This protocol records the November 24, 2026 study design with the December 10 prelaunch amendments, the [December 16 amendments](#amendments-of-16-december-2026) after AUD-017, the [Flickr originals](#flickr-originals-16-december-2026) amendment of the same day and the [December 17 amendments](#amendments-of-17-december-2026) after AUD-018. The amended design remains under review. It covers
paired evaluation of research JPEG profiles using whole-photo
scores, separate training and calibration groups, and a prespecified confirmation
decision.

> [!IMPORTANT]
> Protocol 3.9 is a development design. The [prelaunch audit](audits/0.1.0.md#aud-011)
> records unresolved deviations in source identity, test isolation, detector
> comparison and evidence completeness. The sections below record intended
> checks and earlier validation. No full-cohort confirmation is on record.
> See the [study status](README.md#status) before using the runbooks.

## Contents

- [1. Context](#1-context)
- [2. Goal and scope](#2-goal-and-scope)
- [3. Adversary model](#3-adversary-model)
- [4. Embedding methods](#4-embedding-methods)
  - [4.1. Historical baseline (v0)](#41-historical-baseline-v0)
  - [4.2. Program modes](#42-program-modes)
  - [4.3. Cost functions and adjustments](#43-cost-functions-and-adjustments)
  - [4.4. CPU screening and CNN pilot](#44-cpu-screening-and-cnn-pilot)
  - [4.5. Engineering before launch](#45-engineering-before-launch)
  - [4.6. Preliminary measurements](#46-preliminary-measurements)
- [5. Photos](#5-photos)
  - [5.1. Sets](#51-sets)
  - [5.2. Census](#52-census)
  - [5.3. Split](#53-split)
- [6. Pipeline, checks and reproducibility](#6-pipeline-checks-and-reproducibility)
- [7. Windows](#7-windows)
- [8. Detectors](#8-detectors)
  - [8.1. Judges](#81-judges)
  - [8.2. Training-free targeted tests](#82-training-free-targeted-tests)
  - [8.3. Classic detector](#83-classic-detector)
  - [8.4. Deniability null test of mode 2](#84-deniability-null-test-of-mode-2)
- [9. Whole-photo evaluation](#9-whole-photo-evaluation)
  - [9.1. Three window modes](#91-three-window-modes)
  - [9.2. Pooling, thresholds, sizes](#92-pooling-thresholds-sizes)
  - [9.3. Admitted payload: measure, tolerance, bracket, confirmation](#93-admitted-payload-measure-tolerance-bracket-confirmation)
  - [9.4. Cohorts and denominators](#94-cohorts-and-denominators)
- [10. External control experiment](#10-external-control-experiment)
- [11. Hardware, time, cost](#11-hardware-time-cost)
- [12. Launch order](#12-launch-order)
- [13. Known limitations](#13-known-limitations)
- [14. Open methodological questions](#14-open-methodological-questions)
- [Appendix A. Protocol revision history](#appendix-a-protocol-revision-history)
- [Appendix B. Implementation review, 15 November 2026](#appendix-b-implementation-review-15-november-2026)

## 1. Context

MnemoCode is an offline program (Rust, command line and WebAssembly) for backing up BIP39 phrases and
other secrets. Its steganography module hides an encrypted record in an ordinary JPEG photo (MP3 too,
but it is not part of this study). The record is a container with authenticated encryption (AEAD);
the key is derived from a password with Argon2. Release 0.2.0 shipped without this module. The experiment was designed to inform a future implementation. The payload is no longer limited to a seed
phrase: the program should hold as much as possible while staying unnoticed.

The user takes a photo of their own; the program writes the record into the quantized luminance DCT
coefficients and saves a new file. Users are advised to keep the original encrypted or delete it.

The historical annotations indicate the state reported at each revision:

- **[done]** identifies code with a recorded local check or trial run.
- **[before launch]** identifies a check or change scheduled before production use.
- **[later]** identifies work outside the first study.

## 2. Goal and scope

**Main goal.** For each mode (section 4.2), find the largest payload per photo that the program will
admit: at that payload the best of the detectors trained on the final algorithm, on whole photos,
catches files with a record at most 2 percentage points more often than it fires on clean ones at 1 %
false alarms, using the one-sided bound at the allocated confidence level plus a heuristic margin (section 9.3). Report the confirmed passing prefix and, if tested, the first non-passing rung. A passing top rung leaves the upper endpoint open. Carrier properties convert the admitted rate to coded bits.

**Secondary goal.** Compare the candidates within a mode (rules for zeros and ones, cost adjustments,
J-UNIWARD and J-MiPOD) on paired development data. Confirmation evaluates the selected winner for each mode and eligible band.

What the experiment does not claim:
- statistical invisibility in general: the conclusion applies to the tested detectors, photo sources
  and implementation; "no significant difference found" is not accepted as a criterion;
- invisibility of every single photo: the tolerance applies to a population of photos;
- proven deniability of the "with decoy" mode: computational deniability under the conditions of
  section 4.2 is claimed; the null test (section 8.4) checks the implementation, and the formal reduction
  is written separately;
- the behaviour of the future JPEG writer: coefficient changes are measured (section 6).

The results will guide the choice of algorithm and the program's payload limits. The study is
also intended to support a paper. No broad novelty is claimed: similar real-photo sets exist (ALASKA, REVEAL
2025). The narrow contribution is the admitted payload of a real product on whole phone and camera
photos, with a tolerance fixed in advance, and reproducibility.

## 3. Adversary model

- The adversary gets a file (joint analysis of several photos of one user is not studied).
- Knows the whole algorithm (Kerckhoffs; the program is open), does not know the password or the
  record size.
- Can run any number of their own photos through the program, including every pass of the final
  algorithm, and train a detector on those pairs; can buy the same phone. Therefore the decision is
  made by detectors trained on files of exactly the final algorithm (section 8.1).
- Has no original. (Against a holder of the original and the decoy password, only the deniability of
  the "with decoy" mode holds, section 4.2.)
- The decision is "record / no record"; the main operating point is 1 % false alarms.
- Recompression by messengers and the like is not considered.

Synthetic messages and passwords are derived by a public rule (SHA-256 of path, variant and purpose):
reproducible test data, not secrets. Detector code reads no passwords, messages or change lists of test
files; test stego inputs are built in a separate step before they reach a detector.

## 4. Embedding methods

Payload embedding changes AC coefficients of whole visible 8×8 luminance blocks. When the product requires an unchanged file length, stego-core may also adjust chroma coefficients. The writer records the length decision and the chroma-change count. Color detectors receive the independently reopened JPEG, including any such changes. The main population requires a three-component JPEG.

### 4.1. Historical baseline (v0)

v0 replaces the least significant bit of |q| at |q| ≥ 2 (pairs 2↔3, 4↔5, …), with a binary STC, banks
and density levels; details in version 2.5, section 4.1. It is replaced by ±1 and will not ship.
Earlier revisions used it as a historical targeted control. The current package evaluates stego-core profiles.

### 4.2. Program modes

Common to both modes: sites are the luminance AC coefficients of the whole photo in a keyed order; STC
of height 10 with 128-bit segments; the payload is
`rate:X`, X bits per non-zero AC coefficient; the report estimates coded bits. Converting them to user-content bytes requires the product framing and padding (section 4.5). The pinned `stego-lab` exercises the product writer. The saved JPEG is reopened and the synthetic payload is compared bit for bit.

**Mode 1, "maximum capacity".** Ternary ±1 STC: the coder chooses both the site and the direction of
a change. Cost function J-UNIWARD (J-MiPOD is a candidate, section 4.3). The rule for zeros and ones
and the cost adjustments are chosen by screening (section 4.4). The layer split of the two-layer STC
must be computable by the reader without the sender: the writer splits it half and half
(`split=half`); against the sender's optimal split this cost at most 0.2 % more changes and distortion on
320 records **[done, version 3.5]**.

**Mode 2, "with decoy".** The decoy is written with a binary STC on the parity of |q| over all
non-zero coefficients (zeros frozen; a one may only grow to 2; twos and above both ways). The coder
chooses only the sites of changes. In an ordinary file a keyed coin chooses the direction of each
change. In a file with a hidden record, its encrypted bits set the directions: the second bit of |q|
through a matrix keyed by the second password, a wet-paper solve over the changed sites with |q| ≥ 2.
The reader of the hidden record computes checksums over the whole photo with their password. There are
no extra changes. Computational deniability is claimed under these conditions:
- the coin and the hidden record's ciphertext are indistinguishable from random; the coin of an
  ordinary file and the solver's random bits come from the system's random generator and are derived
  from no password. Otherwise an adversary with the decoy password would recompute the coin and compare
  it with the directions of the changes. In the reference writer the coin is derived from the seed
  only for reproducibility; the program must not do this, which is checked by reading the code, not by
  the null test;
- the decoy record (framing, salt, nonce, size), the set of changed sites, the number of attempts and the
  behaviour when space runs out do not depend on whether a hidden record is present;
- the parameters of the second-layer solver reveal nothing; the hidden record always fills the whole
  slot, the ciphertext padded with random bytes.

Under these conditions the deception holds even against a holder of the original with the decoy
password. The formal reduction is written separately **[before launch]**. Its core is short: the changed
sites are the same in both cases; the ciphertext is replaced by random bits; with a random message and
a random choice among the solutions, the directions of the free changes are exactly uniform, because
the solutions of a full-rank system over GF(2) correspond one to one to pairs (message, kernel element).
What remains is the rank-deficient event, with probability below 2⁻⁶⁴.

The hidden record is a wet-paper solve: its bits are the checksums of the second bit of |q| at every
site through a dense matrix whose columns derive from the second password's key and the
coefficient's index. The sender solves a system over GF(2) for the second bits of the free changes
(those at |q| ≥ 2; the two neighbours |q| ± 1 differ in that bit) and takes a uniformly random
solution: the free variables come from a random stream. Its size is all free changes minus 64 bits,
at most 8,192 coded bits for the pinned writer: the solve grows as the cube of the size; the system is solved over the
first "size + 64" free changes, and the others take a coin **[done in the writer: `hidden=max`,
`stego_next::wetpaper`]**. The changed sites with and without the record coincide, both records read
back, and the directions of the two files agree in 50 % of cases (a 2 MP photo: 1,495 bits under a
1 KiB decoy, 4,175 bits at load 0.05). The hidden record holds about 15–20 % of the decoy size on
photos where ones are fewer than half of the non-zero coefficients, and less where ones are the
majority (section 4.6). The basis is the double-layered ±1 scheme (Zhang, Zhang, Wang, IEEE SPL 14(11), 2007); novelty
of using the second layer under a separate password is unverified. For detectability, files with and
without the record are identical by construction, so detectors are trained on decoy files with coin
directions **[done in the writer: `coder=binary`]**, and the equality of distributions is checked by
the null test (section 8.4). JPEG only; for MP3 a hidden
record in the record padding later **[later]**.

### 4.3. Cost functions and adjustments

| Model | Source | Implementation | Check | Role in 3.2 |
| --- | --- | --- | --- | --- |
| J-UNIWARD | Holub, Fridrich, Denemark, EURASIP JIS 2014:1, DOI 10.1186/1687-417X-2014-1 | own, Rust | **[done]** matches conseal 2026.11, variant `JUNIWARD_FIX_OFF_BY_ONE` on exact decompression: relative difference 2·10⁻⁸ in the median, at most 4.2·10⁻⁷, at every AC site (zeros, ones and \|q\| ≥ 2 separately) of crops (64–96 blocks) of 4 photos (`juniward-check/all-ac.json`) | main in all screening candidates |
| J-MiPOD | Cogranne, Giboulot, Bas, IEEE TIFS 17:1328–1343, 2022, DOI 10.1109/TIFS.2021.3111713 | two independent implementations, reconciled | **[done]** conseal 2026.11 numbers, 30 tests | mode 1 candidate on the best screening rule |
| J-CRFW | Pan et al., Signal Processing 221:109493, 2024 | two implementations | no authors' code | not used (slow, unverified) |
| UERD | Guo et al., IEEE TIFS 10(12), 2015 | own, Rust | **[done]** matches conseal bit for bit | not used (weaker against neural networks) |

J-MiPOD is a competitor with comparable published results: the order of the methods changes with the
detector, the photo source and the quality (at 75–90 J-MiPOD is clearly worse in some studies; its
high-frequency penalty weakens towards quality 98). So if J-MiPOD wins in some quality bands, the
program can choose the cost function by the photo's quality; the rule follows from the breakdown by
band (section 9.4). Differences of our J-UNIWARD from the authors' reference code (shifted filter
window, rounded pixels) are described in version 2.5, section 4.3.

**Cost adjustments** (all in the writer, **[done]**, checked on one photo: the record reads back and
the flows behave as expected):
- `mul0`, `mul12`, `mul21`: cost multipliers of moves that create or remove a zero, |1|→|2| and
  |2|→|1|;
- `comp=K`: the cost of a move out of class |q| = c (0, 1 or 2) in a block holding n_c such
  coefficients is multiplied by 1 + K / max(1, n_c): the rarer the class in the block, the dearer it
  is to touch;
- `loop=R`: a second pass of R rounds that hold the count of every |q| class (0…5 one by one, ≥ 6
  together) at every DCT mode. From the change probabilities a round computes the expected moves
  between neighbouring classes. The binary coder chooses only sites, so a class whose count would fall
  gets dearer to leave and a class whose count would rise gets cheaper. The ternary coder also chooses
  the direction, so at every class boundary the direction with more moves gets dearer. The step is the
  fourth root of the ratio of the flows, at most ±25 % per round; shifts below half the square root of
  the count (count noise) are left alone. The real STC runs once after the rounds; the costs of the
  best round are kept, so the pass never makes the expected shift worse. The measure of the shift is
  the mean over (mode, class) cells of the squared shift divided by the count plus one; about 1 is a
  shift of the size of count noise. The writer prints its expected value per round and the actual one
  after the coder **[done]**. The former variant balanced moves across the boundaries |0|-|1|, |1|-|2|,
  |2|-|3| and moved the imbalance to the threes (the measurement of section 4.6); with
  boundaries up to |5|-|6| it did not converge. Measured on a Galaxy S21 photo (16 MP, quality 97) at
  load 0.05, the actual shift without the pass and with `loop=8`: keep2 16.8 and 0.31 (7 % more
  changes), grow1 1.25 and 0.43 (+5 %), binary mode 2 3.52 and 1.65 (+10 %), full 0.49 and 0.52 (no
  gain). All 14 records read back. The binary mode stays more visible: a coin sets the direction there,
  and only the choice of sites can balance.

An analyzer built into the program in the role of a guard (check the finished file and warn) and in
the role of a navigator, as well as "best of N", are **[later]**, a second run ([changes in version 3.9](#changes-in-version-39)).

### 4.4. CPU screening and CNN pilot

Scientific screening uses the reserved training paths (section 5.3). The first pass runs on CPU and the CNN pilot follows. Confirmation outcomes remain closed.

**Mode 1 candidates** (cost function J-UNIWARD):

| Rule | Sites | Zeros | Ones |
| --- | --- | --- | --- |
| keep2 | \|q\| ≥ 2 | untouched | untouched; 2 may only grow |
| frozen1 | q ≠ 0 | untouched | untouched; 2 → 1 allowed |
| grow1 | q ≠ 0 | untouched | only 1 → 2 |
| hfz6, hfz8, hfz10 | all AC | ±1 only at u+v < F (6, 8, 10) | both ways, 1 → 0 allowed |
| full | all AC | ±1 everywhere (classic J-UNIWARD) | both ways |
| shrink1 | all AC | growth forbidden | 1 → 0 for at most one candidate per block, chosen in advance **[implemented]** |

Each rule in two adjustment variants: none and `loop=8`; for hfz and full also with `mul0=4`, for
grow1 and frozen1 also with `comp=2`. There are 22 base variants. The selected profiles proceed to the main comparison alongside the prespecified standard J-UNIWARD family (`full`). Tuned `full` σ variants can qualify through the screening ranking. Keep2 remains a screening control.

**Mode 2 candidates:** binary grow1 (`coder=binary`) without adjustments, with `loop=8`, and with
`mul12=1.5` + `loop=8`.

**Screening photos:** 2,000 photos of the training part by hash, after the common training list. Devices
are split 3:1 by hash: about 1,500 photos to train the classic detector, about 500 to assess it.

**Screening loads:** 0.02, 0.05, 0.1, 0.2 bits per non-zero AC.

**What is measured** **[done in code: `screen_variants.py`, `screen.py`, `cpu_stage.sh` with `STAGE=screen`]**:
- shifts of the counts of |q| = 0…3 at every DCT mode, normalized by the spread of these counts among
  clean photos of the same class (quality band and size), and the same shift within the photo, as the
  writer prints it (section 4.3);
- DCTR with Kodovský's ensemble (section 8.3) on two windows of every variant: by the variant's own map
  (the window an analyst of that algorithm would pick) and one random window common to all variants of
  the photo. The ensemble is trained on map-window pairs of the training devices; on the assessment
  devices P_E, AUC and the share caught at 5 % false alarms (threshold from the clean assessment
  windows: a guide, not a test), with device-bootstrap intervals;
- number of changes, distortion in the model's costs, share of changes with a free direction (mode 2);
- the null test of mode 2 (section 8.4).

**Convolutional ranking** **[implemented; production run pending]**. One network B (section 8.1), trained once on a mixture of
the windows of mode-1 candidates at load 0.05 from the screening training devices. Each base profile contributes one estimated pair per common training photo, with its σ settings rotated across those photos. Random positive windows are included when a setting supplies one. The network ranks the
candidates by the share caught at 5 % false alarms on the assessment devices. DCTR ranks candidates
differently from neural networks, especially at low loads. This run is also the GPU pilot: speed,
memory and batch size, from which the cost estimate is refined.

Candidates are compared on the common photos accepted by all compared variants; the capacity refusal
rate of each variant is published, so that a tighter rule does not win through a different set of
photos.

**Rule for choosing finalists** (in advance): for mode 1, among the variants other than keep2 and full,
every variant gets two ranks: by mean DCTR P_E at loads 0.05 and 0.1 (higher is better) and by the
share caught by the convolutional network at 0.05 (lower is better). The finalists are the two variants
with the smallest sum of ranks; at an equal sum the one with the smaller normalized count shift wins.
Without the convolutional ranking the DCTR rule remains: if P_E differs by less than 1 pp, the smaller
shift wins. The third finalist is the better of the two with the
J-MiPOD cost function. For mode 2, the one best variant by the same rule. Four finalists in total.
Screening is only a guide: a classic detector on 1,500 photos is weaker than the final judges, so the
payload decision is made only in the main stage.

### 4.5. Engineering before launch

- **Record format**: the run measures payloads as `rate:X` (coded bits per non-zero AC); mode 1's
  layer split is the reader's rule `split=half` **[done]**. The content bytes of a typical photo follow
  from the product format's buckets, padding and framing when the ±1 format is fixed **[later, before
  the product ships]**; the report gives the coded bits.
- **STC settings.** The pinned product writer supplies height 10 and 128-bit segments. Earlier sweep results remain in the revision history. The current screening and finalist manifests do not tune these settings.
- **Second-pass speed** **[later]**: now 10–35 s per 2.6 MP photo; the cost estimate of section 11 uses
  the measured speed.
- **The read-back check** of every record stays (section 6).

### 4.6. Preliminary measurements

Four public photos (Huawei P8, Mate 10 Lite, Huawei P9, Galaxy S21; 9.7–16 MP, quality 95–97), the
reference writer, J-UNIWARD, one seed per record size; the measurement's results file is kept in the
local research archive, outside the repository; the numbers are preliminary.

- The binary code (mode 2) makes 0.4–8.9 % more changes than the ternary one on the same sites for
  1 and 8 KiB records, median 6.7 %.
- On the photo where ones are 79 % of the non-zero coefficients (Galaxy S21), keep2 makes 10–15 % more
  changes than ternary coding over all non-zero coefficients and shifts the counts the most: at 8 KiB,
  3,615 fewer twos and 2,298 more threes, 4–6 square roots of their numbers. On the other three photos
  the rules differ by up to 8 %.
- A free direction exists for 99 % of mode 2 changes on photos where ones are fewer than half of the
  non-zero coefficients, 85 % on the P9 (64 % ones) and 50 % on the S21 (79 % ones). The former balancing
  (three rounds) raised the share to 90–100 % at the cost of 7–10 % more changes on the S21. Room for
  the hidden record is 57–197 bytes under a 1 KiB decoy and 516–1,699 bytes under an 8 KiB decoy.
- At 1 KiB the count shifts of all rules are below half of the count noise.
- Read-back of the binary records succeeded 24 times out of 24.

## 5. Photos

### 5.1. Sets

*Restored in version 3.7; Flickr added in version 3.8, its full list in version 3.9.* The four lists hold 29,271 entries: the inventory of version 3.5 with the 46
VISION replacements of 15 November, and the Flickr list of 8,152 (how many are readable will be known from the census).

| Set | Photos | Source | What it is |
| --- | --- | --- | --- |
| CSAFE MCSIDB | 6,998 | figshare (files from ZIP via HTTP Range) | iPhone 11, 12, 14, Galaxy Note10, S20, S21; 10 units each |
| FloreView | 4,437 | lesc.dinfo.unifi.it | 46 devices upstream; the list holds 42 unit keys |
| VISION | 175 + 2,763 + 46 | lesc.dinfo.unifi.it | 35 devices; the 46 were added on 15 November |
| mixed sets | 2,001 + 1,001 | VISION and Wikimedia Commons | additional photos |
| IMAGINE | 1,219 | kisi.pcz.pl | cameras |
| Wikimedia Commons | 1,215 | upload.wikimedia.org | camera originals selected by EXIF |
| Photography Blog | 1,039 | img.photographyblog.com | review samples, up to 100 MP; test only |
| ALASKA, Unsplash | 215 + 10 | alaska.utt.fr, Unsplash | not camera originals; diagnostic group outside the primary cohort |
| Flickr | 8,152 | a local copy of the originals, pinned by SHA-256; the rest from live.staticflickr.com | candidate camera originals selected by EXIF; one model per account, at most 2 photos per account on different days, at most 40 per model; every part |

Cleaning and roles as in version 3.5. `source_roster.py` checks the four lists against the digests in
`source-roster.json` before any download or reuse; IMAGINE rows and the Flickr rows without a pinned
original carry no digest, so the photo receipt of the first download fixes their bytes. A Flickr download
counts only when its frame has the listed width and height, in either orientation, and its EXIF names
a camera make or model; any other file is refused and gets no receipt, and an earlier download that fails
the same check is moved aside and loses its receipt. Photos are not published, only lists with URLs and SHA-256.

The feasibility estimate of version 3.6 counted the reduced list and no longer applies. With the
restored list the training pool gains the IMAGINE and Commons cameras; the census gives the actual
counts per part, band and device, and public results must record them. A shortfall does not justify
relaxing the registered admission thresholds.

The Flickr survey may nominate files whose dimensions are missing from its API response. Admission requires the downloaded JPEG's EXIF pixel dimensions to match its encoded dimensions, allowing orientation reversal. A missing or inconsistent value excludes the file. Every admitted primary photo needs a scene hash. Exposure of any member excludes held-out members of its scene, even if the exposed member is outside the final cohort.

### 5.2. Census

The census checks Flickr dimensions against EXIF and rejects missing, excluded or
unreviewed camera identities and files with editing markers. The resulting eligibility
decision still depends on the accuracy of the recorded metadata.
[AUD-011-FUN007](audits/0.1.0.md#aud-011-fun007--medium--frozen-flickr-roster-and-admission-do-not-enforce-the-declared-camera-original-population)

`census.py` **[done]** reads headers: luminance quantization table and nearest IJG quality (by the sorted steps; `exact` says whether the table is that quality's standard table step for step, version 3.9),
progressive coding, size, make and model, Software, quality band (`<90`, `90-94`, `95-96`, `97-98`,
`99-100`).
- **Device:** the physical unit where the dataset names it (CSAFE; VISION and FloreView also by the
  file's address, so a photo listed under another set keeps the same key), otherwise make and model.
- **Processed files:** if EXIF Software or XMP names an editor (Lightroom, Photoshop, darktable,
  etc.), the file is not trained on; on a test device it stays in the test as its own group, on a
  training device it is excluded. In a sample of 105 photos, 13 were such files. EXIF is a source
  claim, not proof of untouched output.
- **Luminance table** is taken by the Y component's table selector; unsupported assignments are
  refused **[before launch]**.
- **Small photos:** photos with a short side under 512 pixels (a whole 64×64-block window is
  impossible) are excluded from the primary cohort by the census, before stego, and counted separately
  **[before launch]**.
- **Scene twins** **[implemented; main census and manual validation pending]**: after download and before the census is frozen a perceptual
  hash is computed for every photo; near-identical photos are joined into scene groups (checked
  manually on a sample). The device split stays primary and does not change. Then a rule fixed in
  advance: if the photos of one scene group fall into different parts (training, A, B, test), or onto
  different devices of the training part, every photo of that group is quarantined and takes part in
  no part. The training part is cut by device again (the screening's assessment devices, the network
  screening's validation devices, the folds of the classical null test), so a scene there stays on
  one device (amended on 16 December 2026, AUD-017-FUN002). Each census row carries its group's key in
  the `scene` column. This keeps the device split intact and creates no huge clusters. The number of
  quarantined groups and photos and their composition (sets, devices, parts) are published, because the quarantine changes the target population. The hash does
  not find all cases (crops, other viewpoints); this is a limitation.
- **Photos a detector has seen** **[exclusion mechanism implemented; full census pending]**: a test photo on which an earlier experiment or a
  rehearsal on this machine computed features, trained or scored a model (the registers of
  `rehearsal/qa-exposure`, the list `exposed.json`) leaves the test, with every test photo of its scene
  group. Photos of other parts stay: training on them does the test no harm. The previous inventory flagged 175 test paths and included 131 replacements before the source review. Recompute the net effect on the accepted roster, including byte and scene overlaps under other paths. Publish the final denominator and exclusions by reason and device.

Refinement uses at most one subdivision of each original adjacent load interval. The registered subdivisions are 0.0141, 0.0316, 0.0707 and 0.141. A rung is added only when a development record's own bracket requests it, and the finalist declaration names the SHA-256 of that record. A copy of the record is kept beside the declarations, in the package and in the work folder, and every check resolves the digest to it (amended on 16 and 17 December 2026, AUD-017-API003, AUD-018-API002). A tested intermediate point closes that interval for further subdivision. The last passing tested load remains the reported lower endpoint. The learning margin uses the family named by the current curve result; projected precision counts devices represented in the decision cohort.

### 5.3. Split

- By device: 20 % of keys by hash go to the test whole; for CSAFE, units 9 and 10 of every model go to
  the test (instead of the hash); the 1,039 Photography Blog paths are test-only and their devices are held out whole. Actual shares are published; 20 % is
  not assumed.
- 20 % of the training devices (by hash) take no part in training and are split into halves
  **[done]**:
  - **A**: choice of the epoch and of the window-score pooling (clean and stego photos are both
    scored there);
  - **B**: clean representatives calibrate the thresholds. B also evaluates the prespecified mode-2 neural null test.
- The **test** is opened once, after the model, pooling and thresholds are frozen.
- The default stops before a new census if more than 1% of downloads fail. Record any explicit partial-run override and its missing inputs.
- Report groups fixed in advance: same phone model, another unit (CSAFE); a model never seen in
  training; processed; quality 99–100; progressive coding where present. The 215 ALASKA and 10 Unsplash paths contribute diagnostic results outside the primary cohort. The number of physical devices
  per group is published; where it is small, the result is marked indicative.
- **Training list**: up to the first 10,000 photos of the training part in SHA-256 order of the path, the
  same for all finalists; photos of halves A and B get the same variants beyond the list **[done in
  code]**.
- **Screening** (section 4.4): 2,000 other photos of the training part by hash, by device; A, B and the
  test take no part in screening. A photo whose scene has a photo in the common training list (its first
  10,000) is skipped, and a training list larger than 10,000 grows past the screening photos and every
  photo of their scenes (amended on 16 December 2026, AUD-017-FUN002).
- **External test**: withdrawn in version 3.8. Flickr photos join the inventory instead (section 5.1)
  and fall into the parts by their device keys like any other source.

## 6. Pipeline, checks and reproducibility

**Screening stage** (section 4.4; size CPU workers according to the deployment plan): census, stego of the candidates on
2,000 photos, diagnostics and the classic detector.

**CPU stage for the finalists** (photos assigned to workers by path hash):
1. Verify the available SHA-256, SHA-1 or archive CRC. For entries without a reference checksum, require structural validation and a full decode in an isolated process. Three download passes are allowed. Record missing inputs and any partial-run override.
2. Census and split.
3. Write each assigned Mode 1 or Mode 2 case with the pinned product writer through
   the research CLI. Seeds are stable per photo and variant. Reopen every saved JPEG,
   extract the synthetic record with the recorded lengths, and compare it bit for bit.
   An independent JPEG read checks the changed coefficients and structure against the
   writer profile. The journal distinguishes these outcomes:

   - `ok`: the saved JPEG passed read-back and all writer checks.
   - `refused-capacity`: the requested record did not fit.
   - `refused-format` or `refused-writer`: the input failed the study format or writer eligibility rules.
   - `refused-coding`: the coder could not place the bits.
   - `readback-failed`: extraction failed in the writer or after saving and reopening the JPEG.
   - `invalid` or `invalid-structure`: the saved JPEG failed a coefficient or structure check.
   - `error`: the job crashed, timed out or encountered another execution error.

   The `output_written` flag distinguishes failure before save from failure in the
   saved-file checks. Assigned, missing, written, passed and paired counts are reported
   separately for each method and partition (section 9.4).
4. Windows (section 7).
5. Targeted tests (section 8.2).

Reproducibility check **[before launch]**: the same set of cases run one by one, as a batch, and
interrupted and resumed gives identical changes and identical recovered messages.

Fault tolerance **[done]**: JSON-lines logs survive a torn line; one script instance per pod; helper
pods report every 5 minutes; a rerun continues where it stopped.

**GPU stage**: one pod with 4 GPUs (or 2); the finalists' judges and the experiments are taken from a
queue as GPUs free up **[before launch]**.

## 7. Windows

A window is 64×64 whole JPEG blocks (512×512 pixels) cut from the file's coefficients; nothing is
recompressed.

For training (the adversary makes their own pairs and knows the changes, so this is legitimate):
- **actual** (2 windows): where the variant changed the most;
- **by the map** (2 windows): where the sum of change probabilities by the algorithm's map is highest;
- **random** (1 window).

Windows containing changes are trained on as "clean – stego" pairs. Coinciding windows of different
kinds are removed so that one pair does not get double weight **[implemented]**. Unchanged windows of
a stego file are not labelled positive: their input equals the clean one and the labels would
contradict each other. A random window into which the variant wrote nothing is trained on as a clean
negative with weight 0.5 **[implemented]**. With pooling over the full grid most windows are smooth;
a network that never saw such windows as "no record" gives them randomly high scores in clean and stego
photos alike, which drowns the signal, weakens the judge and inflates the admission.

For judge B a window also holds colour: the Cb and Cr coefficients of the same area (32×32 blocks each
under 4:2:0 subsampling) **[implemented]**.

## 8. Detectors

### 8.1. Judges

The payload decision is made by four judges per finalist. Each is trained on "clean – stego" pairs
whose stego files were made by the finalist's complete final algorithm, with all cost adjustments and
the second pass. Every ImageNet start is pinned by the SHA-256 of its weights in `init/`; a run whose
start differs stops before training (version 3.9).

- **B: EfficientNet-B4** (timm 1.0.31) from the ImageNet start, first convolution without stride (as
  in Yousfi et al., 2020), three channels: luminance and the two colour layers (Y, Cb, Cr) **[implemented]**. Input: `IDCT(c × Q) / 64` of each layer, decompressed by an exact inverse DCT without
  rounding or clipping; colour is stretched to the luminance size by repetition, and grey photos get
  zero colour channels. The review of version 3.1 led to the addition of colour channels:
  the program changes only luminance, while the noise of luminance and colour in a photo is related,
  and an adversary may compare one with the other; the ALASKA2 winners looked at all three layers. If
  colour gives nothing, the network usually learns to ignore it; judges C, D and E still see only
  luminance, and every judge must pass. Training in pairs (the same rotations and flips for a
  pair), AdamW, lr 4·10⁻⁴, weight decay 10⁻², FP32 with TF32 disabled, cross-entropy. Schedule **[done]**: warm-up of 500
  steps; if 2 epochs bring no new best P_E on half A, the step is halved; stop after 5 epochs without
  improvement or at epoch 40. The batch size is set by the pilot and is the same for all finalists
  **[before launch]**. Nothing splits a batch. A run that runs out of GPU memory stops; the stage is
  rerun with a smaller batch, and every run whose recipe differs trains again, so that all finalists
  keep one batch. If the networks a decision reads were trained with different batches, no rung
  passes: an otherwise passing rung becomes inconclusive, and a failing rung remains a failure. Every
  epoch passes every training pair, the last batch smaller when the pairs do not fill it, and a run
  records the photos of the pairs it used up to its chosen checkpoint, apart from the
  photos it could use and its clean negatives (amended on 16 December 2026, AUD-017-DOC001 and
  AUD-017-FUN005).
- **C: SRNet** started from the public JIN weights (DDE Lab, `jin_srnet.ckpt`,
  https://github.com/DDELab/deepsteganalysis/releases/download/v0.1/jin_srnet.ckpt, 19,188,803 bytes,
  SHA-256 `1562673ff66fe14e47244dbaadcd250ed8c77d57f1a0ca598d73e255c32214e3`; sealwatch's loader takes the green channel for luminance alone and unpickles tensors
  only), fine-tuned on the finalist's pairs **[before launch]**. In version 2.5 foreign
  weights were forbidden because they gave one family a head start in a comparison. A judge, however,
  should be as strong as possible, and the start is the same for all finalists. The JIN weights were
  pretrained on J-UNIWARD, so C may be stricter towards J-UNIWARD finalists than towards J-MiPOD. This
  does not harm the admission, since every judge must pass and B starts from ImageNet; in comparisons
  of cost functions it is stated.
- **D: DCTR with Kodovský's ensemble** on CPU, on the full window grid (section 8.3).
- **E: SCA-DCTR**: the same DCTR with each coefficient's contribution weighted by the change-probability
  map, which the adversary computes from the observed file with the finalist's algorithm under the
  declared payload hypothesis **[implemented]**.

**Curriculum of judges B and C.** Stage 1: load 0.2 (positive control). Stage 2: a shuffled pool of eligible training rows from
rungs 0.02, 0.05 and 0.1, with no equal-per-rung sampler, from the stage 1 weights. Then fine-tunes on each rung of the ladder
separately and on the intermediate rungs of the bracket (section 9.3), with an implemented stopping rule: if two checks on half A in a row bring no new best share caught at 1 % false alarms, the step
is halved; training stops after three checks without improvement or at epoch 15. The number of epochs
of every fine-tune goes into the report. If a fine-tune stopped at the epoch limit rather than on a
plateau, the conclusion of that judge at that rung is "inconclusive": a weakly fine-tuned judge would
understate detectability. For each rung the strongest model on half A among those fine-tuned on this
and the neighbouring rungs (by share caught at 1 % false alarms) is chosen, and the choice is frozen.

**Informativeness** (in advance). A judge is informative if on the whole photos of half A at load 0.2
(full window grid, frozen pooling) it catches at least 50 % of stego at 1 % false alarms, AUC ≥ 0.75, and the upper bound of the 95 % interval of P_E < 0.45.
Its support at 0.2 must meet the stego-support rule of a decision cell ([version 3.5, change 5](#changes-in-version-35)):
at least 95 % of the photos assigned to the half-A cohort with a clean and a stego score, from at least
30 devices; a judge with less support is not informative (amended on 16 December 2026, AUD-017-FUN003).
If no judge is informative, an otherwise passing rung becomes inconclusive. A failing rung remains a failure. The current queue has no automatic pooled high-load fallback. Any such change requires a prospective amendment.

**Two seeds** for judge B of each finalist **[implemented]**. For each target rung the strongest eligible B model on half A is
chosen and frozen until the test. This deliberately favours the adversary. Each of the four finalists
gets the full set of judges (B, C, D, E with fine-tunes on every rung): a finalist slightly worse for
one judge may be better against the others and admit more. **The finalist of a mode is chosen on
development** (version 3.4): the one with the largest proposed payload L* on half A (section 9.3; a tie
goes to the lower upper bound U at L*), separately for each band decided on its own; the choice is
frozen before the test is opened, and only the chosen finalist is confirmed. This is also how the
program may choose J-MiPOD over J-UNIWARD in some quality band. Choosing among finalists after the test
would need a correction for the number of chains.

**Learning curve [implemented].** The early `curve.json` is a window diagnostic. The margin used for admission comes from whole-photo scores in `admit-dev.json`. Judge B of the best mode 1 finalist is trained again on the first 5,000 and on the first 2,500
photos of the training list (nested parts of the same 10,000, fixed by the census: a photo the writer
refused stays missing instead of being replaced), with two seeds. The best finalist is the one least
caught by judge B1 at loads 0.05 and 0.1, by the share caught at 1 % false alarms that its training
reports on the validation windows of half A at its best epoch. *Clarified on 14 November 2026
(AUD-001-FUN010) and adopted on 15 November 2026:* this choice is made on the GPU pod before any whole
photo is scored, so it rests on windows, not on whole photos. The development report shows next to it
which finalist the whole photos of half A name (the same B1 models, the cohort, the frozen pooling) and
notes any disagreement. In that case, decide whether to run a curve for the other finalist. The
shares caught at 1 % false alarms are compared on the whole photos of half A (full grid, frozen
pooling) at every rung.
Every one of the twelve curve runs (three sizes, two seeds, loads 0.05 and 0.1) must have ended on a
plateau, by its patience rule rather than its epoch limit or time guard; otherwise there is no margin
and no rung passes: an otherwise passing rung becomes inconclusive (amended on 16 December 2026,
AUD-017-FUN004).
How it enters the tolerance as a margin: section 9.3.

The analyzer built into the program (the future guard or navigator) is never a judge and is not
trained in this run **[later]**. An interrupted training starts over from its start; a finished one is
not repeated. A selection-channel-aware (SCA) variant of the neural judges is **[later]**; SCA-DCTR (judge E) is part
of this run.

### 8.2. Training-free targeted tests

Whole-photo scores (higher is more suspicious), as in version 2.5:
- **chi2** and **beta**: tests of least-significant-bit replacement, for v0 as the historical
  baseline;
- **RJCA-like diagnostic** for photos with luminance quantization steps of 1–2, separately for quality
  100, 99 and other such tables; not the full RJCA attack;
- **r12_low, r12_high, r23_low**: ratios of the counts of small values.

Implemented: shifts of the counts of |q| = 0…3 at every DCT mode, normalized by the
spread of these counts among clean photos of the same class (quality band × size band). Where a test
does not apply, the photo is counted separately as "not applicable". Thresholds come from the clean
photos of half B. During preparation only halves A and B are scored; the test photos are scored once,
at the confirmation (version 3.4). The reference is the clean photos of half B of the same class; a class with fewer
than 20 of them takes the reference of its quality band, then of all of B. The B photos are scored
against the reference they form, so their thresholds are slightly low (more false alarms on clean test
photos, which the report shows). *Implemented on 15 November 2026 after the review AUD-005.*

### 8.3. Classic detector

DCTR (8,000 features) with Kodovský's ensemble (FLD on random subspaces), sealwatch 2026.6, on the
luminance decompressed without rounding or clipping (version 3.5), as DCTR.m and SCA_DCTR.m. In the
screening it works on window pairs, one window by the variant's map and one random window per photo
**[done in code]** (section 4.4); as judge D on whole photos on the full window grid, like the other
judges (section 9.1, mode 1) **[implemented]**. SCA-DCTR (judge E) is the same DCTR
weighted by the change-probability map computed from the observed file. GFR and SCA-GFR are costlier
on CPU **[later]**.

The ensembles of judges D and E are trained on the window pairs of the first 10,000 photos of the common
training list, the list the networks train on (`DCTR_TRAIN_PHOTOS`); the list is the census's,
assigned before any stego, and a photo the writer refused stays missing, as for the networks. The
report lists, for every ensemble, the photos it was trained on, the photos assigned and its window
pairs. This choice was recorded on 15 November 2026, subject to the cost limit below. Before the main
stage, the added cost is estimated from the training times of the screening's ensembles; if 10,000
photos cost more than $30 above 2,500, the ensembles are trained on the first 5,000. The choice is
recorded before the main stage, before any result of judges D and E, and the report names it. Stated on
14 November 2026 after the review AUD-003: before, the number (2,500) was a default of the script and
not in this text, and a refused photo was replaced by the next one of the list.

### 8.4. Deniability null test of mode 2

Screening writes paired JPEGs for each Mode 2 profile with the same synthetic decoy and seed. The hidden twin requests the largest record supported by the pinned writer. The writer applies its 8,192-bit capped record size, reserves 64 free directions and retries smaller record classes if necessary. The workflow verifies matched luminance sites and records any chroma changes from file-length handling. The classical check requires at least 95% paired support, 30 devices and adequate coverage in each of four device folds. The neural check requires the same minimum coverage on each of A and B, plus its per-half minimum number of pairs. Both decoy loads, 0.02 and 0.05,
run on every screening photo. [Version 3.4, change 10](#changes-in-version-34) extended
the 0.05 load beyond the first 500 photos. The adversary gets the original and the decoy
password and therefore knows the sites and directions of the changes. Checked:
- the distribution of directions by mode and |q| class (χ² against a coin over cells with at least 10
  changes, summed over photos), for the file with a hidden record and, as a reference, for the file
  with a coin;
- a DCTR classifier with Kodovský's ensemble on window pairs "with a hidden record – without" (the
  map window, common to the pair), in a cross-validation over four folds of devices (trained on three,
  scored on the fourth): every photo is scored by an
  ensemble trained on other devices; P_E at the ensemble's own threshold (its vote), not tuned on the
  scored photos;
- a convolutional network: judge B of the mode 2 finalist fine-tuned on "with a hidden record – without"
  pairs at load 0.02 on the training photos (its epoch chosen on half A); half A also chooses the
  pooling, the orientation and the threshold by the folded error, and the frozen rule is judged on the
  twin pairs of half B (version 3.5); both halves are read through the cohort, one photo per scene
  ([version 3.5, change 2](#changes-in-version-35)) **[done in code]**.

Criterion: the χ² p-value at least 0.01, the lower bound of the 95 % interval of the classifier's and
the network's folded error min(P_E, 1 − P_E) at least 0.45 (a classifier with its labels the wrong way
round separates just as well). Otherwise the implementation is wrong, and mode 2 goes no further
until the error is found. The test checks the implementation; it does not prove deniability. It does
not see a coin leaking through the decoy password (section 4.2): in the reference writer the coin is
derived from the seed for reproducibility, and the analysis does not give that stream to the
adversary.

## 9. Whole-photo evaluation

### 9.1. Three window modes

1. **Full grid: the primary result.** A grid of whole 64-block windows covering the photo (the last
   row and column aligned to the edges). It depends only on the file's size. Pooling (maximum, mean,
   mean of the top five) is computed over the grid alone.
2. **Selection from the observed file: secondary.** The same deterministic algorithm is applied
   separately to the observed clean file and to the observed stego file: the algorithm's cost map is
   computed from the file itself under a record-size hypothesis declared in advance (not the actual
   size); coordinates for the clean and stego file may differ. Declared (version 3.5): the finalist's
   writer at load 0.05; the two grid windows with the largest sums of change probability; the file's
   score is the larger judge score of the two; thresholds from half B's clean files chosen the same way.
   One hypothesis, so no joint calibration is needed **[done in code]**.
3. **Privileged diagnostic.** The grid window with the most actual changes of each stego file and the
   same window of its original; AUC and P_E of these pairs. Labelled separately, not part of the main
   conclusions and not called an upper bound **[done in code]**.

### 9.2. Pooling, thresholds, sizes

- The pooling (maximum, mean, mean of the top five over the grid) is chosen on half A from
  "clean – stego" pairs: the one with the largest share caught at 1 % false alarms (threshold from the
  clean photos of A), mean over loads 0.05 and 0.1. The choice is frozen; thresholds are then set on
  half B's clean photos.
- **Calibration sufficiency** (fixed in advance): before training a table of the actual sizes of A, B
  and the test is published (photos, physical devices, and conditional "make + model" groups, which are
  not counted as confirmed units). The admission is decided at 1 % false alarms only, and B must have
  at least 1,000 clean photos of the cohort (one per scene, as specified in [version 3.5, change 2](#changes-in-version-35)) and 30 device groups
  for it (version 3.4). The census prints these
  sizes. A deficient B requires additional independent calibration data or an inconclusive admission. Main-stage preflight stops by default; screening emits a warning. The four primary judges use the global clean B threshold for each eligible band. Select the (floor(0.01n)+1)-th largest clean B score and flag strictly higher scores. Ties can lower the realised false-alarm rate. The targeted analysis also reports 5% descriptively.
- Maximum and top five grow with the number of windows. The full grid is kept; false alarms on clean
  test photos are published by size band and by source. Where a band has few calibration photos in B,
  this is stated; size-band thresholds are used only if declared in advance and every band has enough
  calibration photos.

### 9.3. Admitted payload: measure, tolerance, bracket, confirmation

The power projection uses the confirmation allocation of 0.05 / (k + 1), where k is the number of quality bands with a separate decision. Development supplies the estimates for that projection.

- **Measure.** For judge j, mode and rung L: the detection excess E = TPR − FPR at the threshold frozen
  on the clean photos of half B for 1 % false alarms. TPR is the share of stego caught on the test,
  FPR the actual false-alarm rate on the clean versions of the same test photos (the cohort's photos
  that have both scores, as specified in [version 3.5, changes 2 and 5](#changes-in-version-35)).
  Use the full window grid and frozen pooling.
- **Scope** (version 3.5). The conclusion speaks for whole JPEG photos as the listed test devices
  produced them under the listed conditions; the report opens with that list. For other cameras,
  settings, processing, recompression or sources the result is unknown.
- **Interval.** On development the nominal one-sided confidence level is 95%. Confirmation uses 1 − α at the allocation below. U_j(L) takes the larger of (1) the bootstrap clustered by device key (a physical-device identifier where available, otherwise a proxy such as make and model), 10,000 resamples, all versions of one original kept together, B resampled in the same
  rounds for the threshold's uncertainty, and (2) the exact bound for the scope: the bound for unequal
  probabilities of TPR at half the allocated alpha minus that of FPR at half that alpha, over the cohort's photos, one per scene
  ([version 3.5, change 2](#changes-in-version-35)). No correction over judges is needed: a rung is admitted only if every judge passes, and
  such an intersection-union test holds its level by itself.
- **Coverage of the intervals** **[done in code]**. With 30–40 device groups the bootstrap may give
  intervals that are too narrow. Coverage is checked on development data by a double bootstrap over
  devices for every finalist, judge and rung with E < 0.5 on A; where it is below 0.95, every bound is
  widened by the measured factor ([version 3.5, change 6](#changes-in-version-35)). This diagnostic uses development α = 0.05. It does not establish achieved coverage at each confirmation allocation.
- **Heuristic margin for a stronger adversary.** d is the gain in the share caught at 1 % false alarms on half A
  when going from 5,000 to 10,000 training photos (mean over two seeds and rungs 0.05–0.1). The margin
  is the larger of 2 · max(d, 0) and the extrapolated gain from 10,000 to 40,000 photos: a power law of
  the share caught (a − b · n^(−γ)) is fitted through three points, the third being 2,500 photos; this is
  an adversary with four times as much data. If the law does not fit (the points do not grow),
  m = 2 · max(d, 0). Note (version 3.4): with diminishing gains the next two doublings add d·r and d·r²
  with r = 2^(−γ) < 1, so the continuation d·(r + r²) never exceeds 2d and m = 2 · max(d, 0); the third
  point checks this shape. If the gains do not diminish (the gain from 5,000 to 10,000 is at least the
  gain from 2,500 to 5,000), m = d·(r + r²) with their observed ratio r ≥ 1. All shares are of whole
  photos of half A (full grid, frozen pooling). If d > 1 pp, record a decision on expansion before confirmation. The four lists hold 29,271 paths before partitions or exclusions (section 5.1). Whether the training part holds 20,000 photos besides the screening photos and their scenes is read from the census (after exclusions, the quarantine and the screening's reservation), not from a list total; if it does not, an extension needs new inputs and a dated amendment. The extended list grows past
  the screening photos and never takes them in; before the extension the 10,000-photo runs are kept
  under their own names and stay the curve's third point, and the margin does not take a run on more
  photos for that point (AUD-005). This is a product heuristic
  outside the 95 % statement: one judge, one finalist; it does not account for future detector
  architectures. It is added to the bound of every finalist, judge, rung and quality band, and for none
  of them is it an upper bound of what more training could gain; the mean over rungs 0.05 and 0.1 does
  not bound the gain at either of them (wording added on 14 November 2026, AUD-001-FUN010; the report
  says the same beside every admission).
- **Calibration and rejection.** Use the threshold frozen on clean B. Check the observed clean-test FPR against the 0.5–2% corridor. The exact-1% test ROC with fractional ties is an additional rejection guard. For each of B/C/D/E take the larger of the widened upper bounds at the B threshold and on that ROC, add the development margin, and compare with 2 percentage points. An excess gives a failure even outside the corridor. If the bound passes but calibration falls outside the corridor, the result is inconclusive. The 0.2 positive control must identify at least one informative judge. The separate mode-2 null gate also applies.
- **Bracket on development data.** First without the test: E is estimated on half A (threshold from B)
  on every rung of the ladder. Between the last rung in the consecutive passing prefix and the first non-passing rung, intermediate rungs
  are added (stego, windows, judges fine-tuned on them) by a rule: one, the geometric mean of the two
  rungs; two, splitting the interval into thirds on a log scale, if the rungs differ by more than a
  factor of four; only the registered subdivisions of section 5.2 qualify, each with the digest of the
  record that requested it. The added rungs go into the protocol record before the test is opened. The proposed payload L* is
  the last rung in the consecutive passing prefix on development data; if its bound is within 0.5 pp of the tolerance, L*
  moves one rung down.
- **One confirmation.** The test is opened once. Rungs are tested in order from the bottom up (0.01,
  0.02, … up to L*): while a rung passes, the next one is tested; testing stops at the first failure or inconclusive result.
  The admitted payload is the last rung that passed. Only the finalist frozen on development for the
  mode (and band) is confirmed (version 3.4); the other finalists' results come from development. A sequential test in an order fixed in advance
  needs no correction for the number of rungs: a rung above the first unsafe one can be wrongly admitted
  only after wrongly admitting that unsafe rung itself (the fixed-sequence principle; Maurer, Hothorn,
  Lehmacher, 1995). With valid tests at the allocated level, fixed-sequence error control does not require monotonicity across the tested rungs. An inference about untested loads would require further assumptions. For each judge, report decreases in observed detection excess greater than 0.5 percentage points between adjacent development rungs.
- **Per-band rule.** Within each mode allocate α = 0.05/(k+1) to the overall decision and each of k separately eligible JPEG-quality bands. A separate band needs at least 1,000 test scene representatives and 30 device groups. Freeze its winner and proposed rung on development. A separate band with no proposal receives no admitted rung. The current procedure does not run a separate statistical stratum by non-zero AC count. That count converts a rate to nominal coded bits for a carrier. Product content bytes require its eventual framing, padding and physical capacity.
- **Power** **[done in code]**. From the development data, the half-width of the interval of E at 1 %
  false alarms at the proposed rung is projected to the test by the square root of the ratio of device
  counts (per band for a band decided on its own); the target is at most 1 pp. If it is not
  reached, the decision is inconclusive. This protocol defines no external cohort: version 3.8 withdrew the external test (section 5.3), and the BOSSbase/BOWS2 control of section 10 checks the detectors, not a second population. A future external validation set needs a prospective amendment defining its population before any held-out scores are seen. The 5 % point is reported descriptively and never decides
  (version 3.4).
- **Comparison of candidates** (secondary). The difference in the share caught at 1 % false alarms
  between finalists at the same rung by every judge, paired bootstrap by device on photos accepted by
  both. The
  practical-importance threshold is 2 pp. All comparisons are descriptive, with intervals; no claim
  of one method's superiority is made.
- **P_E and AUC** descriptively: P_E with a threshold tuned on the test itself, labelled as such; AUC
  with mid-ranks for ties.
- **Report.** A table by mode and band: rung (bits per non-zero AC) and estimated coded bits on a typical
  photo of the band, extraction and format check, each judge, AUC, TPR and FPR, E, U, margin m, numbers
  of photos and devices, the capacity refusal rate in the main cohort, the number of fine-tune epochs of
  every judge at the rung, the bracket and the final admission. Failed and inconclusive rungs are kept.
  The report and the paper must compare our data volume with published sets (BOSSbase and BOWS2,
  ALASKA2, ImageNet-based sets of up to 5 million images, LSSD of about 2 million): numbers of photos,
  pixels and 512×512 windows, number of devices and scene diversity. They must explain why we have tens
  of times fewer photos, yet each is a whole camera original of 10–48 MP, so that 10,000 photos give
  about 450,000 windows of 512×512, and how this limits the conclusions (windows of one photo are
  dependent; there are fewer scenes).
- Cells below about 10 devices or 100 photos are descriptive only.

### 9.4. Cohorts and denominators

- The primary test cohort is fixed from the census before stego: test photos except processed files
  and diagnostic groups.
- For every method, size and part a table is published from the census and `variants.json`: assigned,
  recorded, missing, refused for the format, refused for capacity, writer errors, written, passed the
  checks, and per judge the photos with both a clean and a stego score (version 3.9). A capacity
  refusal is neither detection nor evidence of invisibility.
- Estimate detection excess on eligible scene representatives with a valid original and stego score. This is a conditional estimate for images that could be written, checked and scored. Use the full census-assigned cohort as the denominator for paired support. For method comparisons, use the representatives accepted and scored for both methods and report coverage for each method.
- For reference variants report coded bits and bits per non-zero AC. Converting them to content bytes requires the final product framing and padding. For v0 report the actual application payload where recorded.

## 10. External control experiment

The design specifies BOSSbase 1.01 and BOWS2. The active roster sets `external_control: deferred`. Activation requires a rights-reviewed roster for the proposed use or a prospectively registered replacement. A rehearsal with the control disabled cannot satisfy the external-control criteria. See the [data and rights record](data/README.md#source-conditions).

The aim is to show that the data, stego and protocol are assembled correctly, and that our main
detector is not weaker than a known one.

- **Data** as in Boroumand, Chen, Fridrich (SRNet, IEEE TIFS 2019): BOSSbase 1.01 and BOWS2, 10,000
  images each, resized to 256×256 (bicubic with anti-aliasing, like Matlab `imresize`), JPEG quality 75
  and 95; training on 4,000 BOSSbase images and all of BOWS2; 1,000 BOSSbase for selection; test on
  5,000 BOSSbase. The original BOWS2 domain is gone, but the originals are in a TU Dresden archive
  (dud.inf.tu-dresden.de/~westfeld/rsp/); the fetcher checks archive sizes and 10,000 PGM members per source, and records a digest on first download. Establish independent source identity where possible. Fetch failure stops the control stage. Any alternative ALASKA control must be separately prepared and declared.
- **Stego:** classic J-UNIWARD (conseal, ORIGINAL variant on rounded pixels) at 0.4 bits per non-zero
  AC, optimal simulator; not our code.
- **Detectors:**
  - SRNet with the public DDE (JIN) weights, fine-tuned on these data; the weights' exact address
    (github.com/DDELab/deepsteganalysis, release v0.1, `jin_srnet.ckpt`), their SHA-256 and a
    description of their pretraining go into the protocol;
  - our EfficientNet-B4 with the same recipe as the main experiment, from the ImageNet start;
  - DCTR/GFR with the ensemble.
- **Success criterion** (fixed in advance): both networks learn (best selection P_E < 0.45 at each quality; the first-epoch value is descriptive); both reliably catch the high-load case. "EfficientNet is not weaker than SRNet" is
  claimed only from a margin test: the upper bound of the one-sided 95 % interval of the P_E difference
  (EfficientNet minus SRNet) on the 5,000 test images is below 0.02. The absence of a significant
  difference does not show this. If the margin is not met, it is recorded as a limitation of the main
  detector. The published SRNet numbers (P_E 0.067 for QF 75 and 0.176 for QF 95) are
  given only as context: with fine-tuning from the JIN weights instead of training from scratch,
  closeness to them is neither necessary nor sufficient. DCTR/GFR is reported only, not as SCA-GFR.
- Weights fine-tuned in the control experiment are **not used** to start the judges of the main
  experiment; judge C starts from the public JIN weights, not from the control fine-tune (section 8.1).
- **Positive control in the main domain**: rung 0.2 of every finalist on our photos (section 8.1): the
  same cameras, processing, writer and preprocessing.
- The screening CNN pilot provides an early throughput estimate. The main control benchmark runs after the initial training jobs. It measures synthetic 512×512 inputs at eight pairs, with ten warm-up and 50 timed steps by default.

## 11. Hardware, time, cost

The initial plan uses two CPU pods with 32 vCPU and 64 GB each in EU-RO-1. Together they cost USD 2.24 per allocated hour at the 15 November quote. For an explicitly parallel phase four such pods cost USD 4.48/h. Use a standard 1 TB network volume mounted at /workspace on each pod. Keep the volume through CPU and GPU handoffs, then grow it if measured usage warrants. The screening CNN is a single training job. An RTX 5090 costs USD 1.39/h at the observed Secure Cloud tariff. Two cards in one pod cost USD 2.78/h for the independent main-stage chains. Pilot throughput, GPU memory and utilization determine the cost per finished chain. Use identical experimental settings across hardware choices. Earlier resource estimates below are planning scenarios. The total spending limit is USD 500, including storage. The roster and admission thresholds do not change with the equipment budget. Confirm full projected costs inclusive of applicable taxes, data transfer, storage duration and idle compute before commissioning the complete series. Earlier cost ranges describe other hardware assumptions. The CPU split, device floor and independent control must be reconciled before the full run.


Estimates before the pilot, refined by it. The money figures for CPU are useful CPU hours times the
price of a vCPU-hour: an idealised component, not a bill. A pod is charged for the time it is allocated,
by the second, whether or not all of its vCPU work, so the real cost is the sum of each pod's price
times the time it is kept, plus the volume (*added on 14 November 2026, AUD-003-DOC002*).
- **Screening (CPU):** 25 profiles × 4 loads on 2,000 photos, the null-test twins, DCTR features and
  ensembles. From laptop measurements on 12 November, on the order of 900–1,200 CPU hours (with the null test at 0.05 on every screening photo,
  version 3.4) at $0.035 per vCPU-hour of `cpu5c` pods: about $32–42. *Corrected on 14 November 2026
  (AUD-003-DOC002):* the elapsed time is not that total divided by all 64 vCPU, as the earlier
  "about 14–19 hours" assumed. The writing is spread over the pods (its hours divided by all vCPU);
  the features and the ensembles that follow run on the first pod alone, on the coordinator (16 vCPU in the earlier estimate, 32 in the revised plan) and on
  fewer where memory limits how many ensembles train at once. How the 900–1,200 hours split between
  these phases has not been measured, so the elapsed time is not known yet: the screening's own log
  gives it.
- **Convolutional ranking of the screening, also the GPU pilot:** on the order of 10–20 GPU-hours,
  $7–15.
- **CPU stage for the finalists:** 4 finalists × about 17,000 photos (10,000 training, A and B,
  test), five rungs and intermediate ones, mode 2 null-test twins, DCTR and SCA-DCTR on the full grid:
  on the order of 3,500–5,500 CPU hours, about $120–195. Elapsed time is the sum over the phases of
  H_i / W_i, W_i being the single-threaded workers a phase really runs at once, not the vCPU paid for.
  After the writing (all pods), the windows, judges D and E, the targeted tests and the control data run
  on the first pod alone. Scoring the full grid of halves A and B by D and E alone is about 900 CPU
  hours: at least 56 hours on 16 vCPU. The features and ensembles of D and E at full size are not
  estimated, and by the memory plan their ensembles train two at a time on a 32 GB pod. The stage's
  elapsed time is therefore not known yet. The first pod of this stage is the largest available, or
  these steps are divided among pods. Choose the layout before the stage (`RUN.md`, stage 5).
- **GPU stage:** 4 × RTX PRO 4500 ($0.72 per GPU-hour) or 2: judges B (two seeds) and C with per-rung
  fine-tunes for all four finalists, the learning curve with three points, the control experiment, the
  convolutional null test: on the order of 360–480 GPU-hours, about $260–345. The network's speed has
  not been measured yet; the pilot (the convolutional ranking of the screening) will give it. GPU stock
  changes hourly; there is an order of fallback options.
- **Disk:** a 1.5–2 TB network volume for the run, about $60–100.
- **Total:** on the order of $480–700. If the learning curve calls for 20,000 photos, about $150–250
  more. The total is incomplete: it leaves out what is not estimated above (the features and ensembles
  of judges D and E at full size, and the vCPU a first pod pays for while a step uses few of its cores).

## 12. Launch order

1. Record completed pilots, prior exposure and open scientific prerequisites. Freeze the screening rules, code and source identities before the scientific screening.
2. Run the census and screening. Record actual eligibility, exclusions and prior-exposure reconciliation. Compute the CPU screening and GPU pilot ranks, then run the J-MiPOD follow-up. Keep the pinned product STC configuration.
3. Freeze the four selected families when supported by those results, their final manifests, and the D/E training cap. Record any deviations prospectively.
4. Prepare the assigned carriers and run development training, whole-photo assessment, controls and learning-curve analysis. Resolve any expansion on development data, preserving the original learning-curve point. Refine the bracket on development.
5. Record the chosen models, rungs, thresholds, pooling and effective configuration, including the development seal, before held-out scoring. Score the fixed plan and decide the consecutive passing prefix. Retries finish the same confirmatory analysis.
6. Verify archive bytes, member manifests and the confirmation receipt. The supervisor has a bounded download hold and can request pod shutdown when it expires. Record verified download and actual shutdown separately.
7. On the operator's computer, `fetch_loop.sh` retrieves verified archives, `science_index.py` indexes the evidence, and `final_report.py` and `figures.py` regenerate reports and figures. The current index can accept an archive after the entire CNN result tree is lost. The source-volume deletion hold remains in effect. Verify completeness against the independent run inventory before considering removal.
8. Before the admitted load is used in StegoCode, run the product equivalence gate (version 3.9) and record its result with the load.

**Decisions to record before freezing the protocol** (the scope of the conclusion was set on 13 November in section 9.3): the 2 pp tolerance as an upper bound at 1 % false
alarms (section 9.3); the 0.5–2 % false-alarm corridor; excluding v0, UERD and J-CRFW from neural-network training (sections 4.1, 4.3);
SRNet from the JIN start as a judge (section 8.1); Flickr photos in the inventory for training and
test (version 3.8, section 5.1). The three-channel judge B remains provisional until the freeze (section 8.1).

## 13. Known limitations

- The admitted payload applies to the tested judges, photo sources and implementation. A stronger
  future detector may lower it; the learning-curve margin accounts for this only in part.
- The tolerance applies to a population of photos, not to every single photo.
- The learning-curve margin is a heuristic, not a statistical guarantee. It is measured on one
  finalist, named by a window-level value before whole photos are scored (section 8.1).
- With few devices the bootstrap intervals may be narrow; their coverage is checked (section 9.3).
- Judge C from the JIN start may be stricter towards J-UNIWARD than towards J-MiPOD.
- There are fewer scenes than in sets of millions of images; the pixel volume is comparable to sets
  of hundreds of thousands, but windows of one photo are dependent.
- The second pass retains the round with the lowest estimated aggregate count shift. Individual cells can remain imbalanced, and the realised post-coding shift can increase (section 4.3).
- Only judge B sees colour.
- For the modes, coefficient changes are measured; the future JPEG writer is checked separately later.
- The cost adjustments (multipliers, block composition, second pass) are tuned on our diagnostics; the
  final conclusion is still made by judges trained on windows reconstructed from the reference coefficient changes.
- The deniability of mode 2 is computational and holds only under the conditions of section 4.2; the
  null test checks the implementation; it says nothing about other leaks (user behaviour, metadata).
  The adversary sees that the decoy mode was used, so knows that a second record is possible and may
  demand the second password; it cannot prove that the record exists.
- Screening on 2,000 photos with a classic detector is weaker than the final judges and may choose the
  wrong finalists.
- A perceptual hash does not find all scene twins.
- The subgroup "same phone, another unit" rests on 6 CSAFE models; intervals there are wide.
- Processed photos and sources of different kinds: EXIF is the source's claim, not proof.
- Joint analysis of several photos, recompression and RAW are not studied.
- A judge exported into StegoCode as a local check measures that one detector. A low score is neither
  a probability that the photo is safe nor a bound for other or stronger detectors (version 3.9).
- Comparison with other programs and detector-guided selection among candidates are outside this run;
  each needs its own protocol (version 3.9).

## 14. Open methodological questions

1. Does the admitted-payload criterion address the stated estimand adequately, given E = TPR − FPR at the threshold from B, the 0.5–2 %
   false-alarm corridor, the "every judge passes" rule without a correction over judges, the
   correction over bands, and the 2 pp tolerance?
2. Is the bottom-up sequential test of rungs correct with a single opening of the test?
3. Are screening, training, selection (A), calibration (B) and test separated enough? Is there any
   leakage?
4. Are the judges (three-channel B4, SRNet from the JIN start, DCTR, SCA-DCTR) strong enough, and is it
   right to pick the stronger seed on half A?
5. Is the margin reasonable: the larger of 2d and a power law extrapolated from three points (2,500,
   5,000, 10,000)?
6. Could the second pass that balances the flows create a new trace our diagnostics do not see and the
   judges see only with more data?
7. Is screening on 2,000 photos with DCTR and one convolutional network on a mixture of candidates
   enough not to lose the best candidate?
8. Are the conditions for computational deniability of mode 2 (section 4.2) and the null test on the
   same decoys sufficient?
9. How should the bands for the per-photo rule be set so as not to overstate confidence in small
   bands?
10. What else is needed for reproducibility if the photos cannot be published?
11. Which remaining limitations prevent a confirmatory interpretation?

<a id="0-protocol-revision-history"></a>

## Appendix A. Protocol revision history

This appendix appeared as section 0 in earlier copies of protocol 3.9.

### Amendments of 18 December 2026

These amendments follow the [AUD-020](audits/0.1.0.md#aud-020) and [AUD-021](audits/0.1.0.md#aud-021) audits and await the freeze of version 3.10, like those below. No screening or confirmation result was seen before them. Most make the code follow the rules as registered; the items that add or change a rule say so. The thresholds, the ladder and the judges do not change.

- **Boundaries (sections 4.4, 8.1 and 9.3).** Decision values are shares of photo counts, compared at a resolution of 10⁻¹², so that rounding never decides a boundary. A bound of exactly 2 pp passes: without widening (coverage factor 1) the bound is U itself. L* moves one rung down when the bound of the last passing rung is 1.5 pp or more, inclusive, overall and in a band. A whole-photo gain of exactly 1 pp is not more than 1 pp. Finalists whose P_E differ by exactly 1 pp are no tie; less than 1 pp is.
- **The decision on 20,000 photos (section 8.1).** When the whole-photo gain from 5,000 to 10,000 photos is more than 1 pp (`margin.decide_20000` in the development record), the development seal is refused until the work folder holds `decision-20000.json` with that gain and the decision, `keep-10000` or `expand-20000`; the seal binds the file. The window-level curve (`curve.json`) stays a diagnostic.
- **Fine-tunes (section 8.1).** Judges B and C are inconclusive at a rung when any fine-tune of that rung, of either seed, stopped without its plateau, whichever model the rung selects.
- **Null tests (section 8.4).** New: the null network must have stopped on its plateau (stopped `converged`, plateau reached); any other stop fails the gate. Both null tests fold the error exactly from photo counts, so that a P_E of 0.55 folds to 0.45 and passes. The admission recomputes both tests before it takes their verdicts: the classical test's classifier result from the archived pair scores, the network's judgement from the scores, census, scenes and writer receipts its record binds. An error of the null test's evidence (a score that identifies no verified pair, a family without a twin) is reported as such and is no failed test.
- **Bracket (section 9.3).** A cell with no eligible photo, or a scored rung with no photo matched in the cell, is final and inconclusive and keeps no bracket open; only scores still to come do. A development record requests only the rungs its own rung statuses give, overall and per band; a record made with a rehearsal's relaxed thresholds is refused as a request.
- **Finalists and declarations (section 4.4).** A screening summary is a decision only when its finalists follow from its own rows under the rule, recomputed with the network's recorded shares where the summary used the network; a Mode 1 finalist is never a binary-coder profile, and the Mode 2 null test needs exactly one row with its outcome at each of 0.02 and 0.05. The screening list must be the generator's own, and the J-MiPOD follow-up the list of the Mode 1 finalists' base profiles of the summary that named them. Every rung variant carries exactly the keys the generator gives it. Variant, family and profile names are plain path components.
- **Census (sections 5.1 and 5.2).** A photo is read only when its frame is baseline, extended sequential or progressive Huffman coding, with one frame header and at most 220 million pixels (the frozen Flickr list holds an original of 169 MP); others are excluded as `unsupported-frame`. New: an RGB-coded JPEG, whose first component is red, is excluded as `unsupported-jpeg-colour`. A photo the census cannot read is listed with its reason, and the census stops when such photos exceed 1 % of those present. The camera-identity table's reasons apply to the Flickr list, as this section says, not to every set. A model that EXIF names without its make takes the make from the model's first word; where that is unknown, a model key is excluded as `missing-camera-make`, so that one model is one device key. The ALASKA and Unsplash photos are test photos outside the primary cohort, with device keys of their own. The scene inventory must be of the current hash version and of the verified photo inventory.
- **Scene groups (section 5.2).** Near-identical photos are still joined into connected groups, so that every near-identical pair stays on one side. Each group's diameter, the largest Hamming distance of two of its hashes, is recorded; a group wider than the distance is listed for the check of the census before the stego.
- **Photo downloads (section 5.1).** Every machine checks a photo with one decoder, jpeglib in a process of its own under a memory limit, and any libjpeg warning fails the check. A photo already on the volume, a new download and an uploaded original pass the same checks, and the receipt step repeats them. Bytes that match a published digest and do not decode cleanly fail at once (`damaged-jpeg`). When the decoder gives no answer (it did not start, or ran out of time), nothing is known about the photo: a file already there stays with its receipt, and the photo is a failure to try again. The receipt step leaves out every photo the last fetch reported as failed. First-download receipts name the decoder. The census, the scene hashes and the stages' Python environment refuse a Pillow older than 13.0.0, whose JPEG path has a known heap overflow.
- **Training (sections 5.3 and 8.1).** The partition settings the census was cut with bind every training run: each run records them, and the GPU stage, every run and the seal refuse other settings; partition overrides are refused on a production GPU stage. Training rows are read in a fixed order, so that the seeded batches do not depend on the order the window tables were written in. Judges D and E train on 5,000 or 10,000 photos only, and the seal binds the recorded number.
- **Reports (sections 5.2, 5.3 and 9.3).** The report publishes the census's exclusions by reason with their sets, devices and parts, the scene-quarantine groups with their sizes and composition, and the eligible photos per part and band with physical units and model keys counted apart. The volume table adds the number of scenes and names the published sets the protocol cites. An admission of the top rung says that the upper endpoint is open. A confirmation with nothing to confirm says why, per mode and scope, from the development record, and the public summary gives each decision a coded reason. The finalist comparison gives each finalist's assigned, scored and refused photos and lists the cells it leaves out; the descriptive table gives each threshold's half-B photos per size band.
- **Report groups (sections 5.3 and 9.3).** The confirmation scores the processed and the diagnostic (ALASKA, Unsplash) test photos, one per scene within each group, beside the cohort; no decision reads them, and the decisions are the same without them. For every judge at each confirmed rung the report gives the whole primary cohort and each registered group with E = TPR − FPR at the frozen threshold, TPR, FPR, the photos with both scores, physical devices and model keys. Another unit is a CSAFE test unit of a phone model that has a unit in the training part; a model never seen in training is an EXIF make and model of no photo of the training part (halves A and B do not count); quality 99–100 and progressive coding are read from the census, processed and diagnostic from its groups. A group with fewer than 10 physical devices or fewer than 100 photos is marked indicative; model keys do not count as physical devices.
- **External control (section 10).** New: "both reliably catch the high-load case" means a test P_E of at most 0.20 at quality 75 and at most 0.35 at quality 95 for each network, at the control's load of 0.4 bits per non-zero AC. These values are provisional (about two to three times the published SRNet error) and are to be settled before the control is activated.
- **Implementation note (sections 4.4, 8.1, 8.4 and 9.3).** The code decides these ties and constants, which the sections above do not state: a pooling tie goes to the larger mean share caught, then the lower mean P_E, then the order max, mean, top five, and judge B's pooling is chosen from both seeds; a tie of models goes to the first candidate (B1 before B2, the lower rung first), and a full tie of winners to the first family of `families.json`; each coverage study uses 2,000 bootstrap rounds (the admission 10,000), and a study bound of zero width counts as a ratio of 0 when it covers the true value and 10 when it misses it; the ROC guard's exact part is the bound of ceil(TPR · n) caught at alpha, minus 1 %; the informativeness interval is a 1,000-round device bootstrap; a new best epoch needs an improvement above 10⁻⁴, which decides between a plateau and the epoch limit; a step takes a quarter as many clean negatives as pairs, and the 500-step warm-up applies to fine-tunes and the null network too; the screening network chooses its epoch on a tenth of the training devices and stops after 12 epochs; each classical null fold needs at least 5 photos and each half of the neural null 30 pairs; the DCTR ranking reads the map window's P_E; in the screening, as in the targeted tests, a class with fewer than 20 clean photos takes the count spread of its quality band, then of all photos; up to 0.5 % of photos may fail windows, screening features or D/E scoring in development; the null network starts from B1's stage 2 on map and random windows, chosen by P_E, with 15 epochs and patience 3; a training run's time guard is 30 hours; the development seed is 20261112.

### Amendments of 17 December 2026

These amendments follow the [AUD-018 audit](audits/0.1.0.md#aud-018) and await the freeze of version 3.10, like those below. No screening or confirmation result was seen before them. They bind the declarations to the evidence they rest on and bound what a photo source can make the pipeline read; the finalist rule, the admission rule, the thresholds and the judges do not change.

- **Finalists (section 4.4).** The main declaration names the SHA-256 of the final screening summary and holds exactly its finalists: the two Mode 1 J-UNIWARD finalists, the J-MiPOD finalist, the Mode 2 finalist when its null test passed at 0.02 and 0.05 (section 8.4), and standard J-UNIWARD. A null test the screening could not support (fewer than 95 % of the eligible photos paired, fewer than 30 devices, a fold too small or a failed fold ensemble) does not pass: its row says why, Mode 2 goes no further and the other finalists stand. The main package, the main CPU stage and the development seal refuse another set or another summary, and a summary whose finalists break the rule of section 4.4 is no decision.
- **Intermediate rungs (section 9.3).** The development record that requests an added rung is kept beside the declarations, named by its SHA-256, and travels with the package and the work folder. Every check resolves each `requested_by` to its record and requires the record to request that load for that family, for the whole cohort or in a band. The main CPU stage accepts a record only when it is the work folder's current development record or one an earlier round kept there.
- **Pinned Flickr originals (section 5.1).** `flickr_originals.py` accepts a Flickr list that differs from the roster only when it is byte for byte the list that a stopped run announced in the roster (`flickr_pending_sha256`); an edited, rebound or removed pin stops it before it writes anything. Every staged original must have its pinned SHA-256, whether linked or copied.
- **Download bounds (section 5.1).** No response is read beyond the listed size, the requested ZIP range, or 256 MiB for a row without a size, and a ZIP member is inflated no further than its listed size. A larger response fails as `too-large` and is not tried again.
- **Scene distance (section 5.2).** Scene grouping keeps the Hamming distance 8. The census refuses an inventory made with another distance or naming none, and `scenes.py` refuses a distance outside 0 to 64.

### Flickr originals, 16 December 2026

This amendment awaits the freeze of version 3.10, like the next. No screening or confirmation result was seen before it. It changes how the photos of the frozen Flickr list are obtained; the selection of rows, the census rules and the admission rule do not change.

- **Reduced copies (section 5.1).** Since about 5 December 2026 Flickr has answered an anonymous request for an original (`…_o.jpg`) with a reduced copy of about 1,024 pixels without EXIF, and its download page (`photo_download.gne`) refuses scripts and points to the photo's page. The census would have excluded every such copy as missing its camera identity or dimensions. `fetch_photos.py` now accepts a Flickr photo only when its frame has the width and height of the list (the original's, from the Flickr API), in either orientation, and its EXIF names a camera make or model (every row names a model). The size alone cannot tell the copy from the 482 originals of the list that are no larger than it. Any other file is recorded as `not-original` and gets no first-download receipt, and an earlier download that fails the same check is moved aside (`.not-original`) and loses its receipt.
- **Pinned originals (section 5.1).** A local copy holds originals of most of the list (5,567 of the 8,152 IDs were found at full size on 8 December). `flickr_originals.py` first checks the four lists against `source-roster.json`. It then checks each file that bears a row's photo ID: a complete, decodable JPEG that passes the same test as a download. It writes the file's SHA-256 and size into the row and marks it `upload`, and it stages the file under the row's path. No other field of a row changes. The staged files are copied to the photo volume before the CPU stage. The fetcher never downloads a pinned row and accepts only its pinned bytes. The tool updates the list's digest and the combined digest in `source-roster.json`, and records there the digest of the list with every pin removed (`flickr_unpinned_sha256`), which equals the digest the list had when version 3.9 froze it. Its report on the photo disk lists every file it left out and why.
- **Failures.** A download is tried again after a network error, HTTP 408, 429 or 5xx, or a file that fails its check (byte count, digest, a truncated or undecodable JPEG). A photo the source no longer has (404, 410, or Flickr's "photo unavailable" image), another refusal, a file that is not the original or a pinned original missing from the volume is not tried again. When every failure of a pass is of these kinds, the CPU stage makes no further pass. The fetch report names the reason of each failure. These failures count towards the existing 1 % limit on missing photos like any other (RUNPOD.md, `PHOTO DOWNLOAD INCOMPLETE`). Unpinned Flickr rows that yield no original therefore stop the stage unless `ALLOW_PARTIAL=1` is set.

### Amendments of 16 December 2026

These amendments follow the [AUD-017 audit](audits/0.1.0.md#aud-017) and await the freeze of version 3.10. No screening or confirmation result was seen before them. They tighten how photos are assigned and how evidence counts; the admission rule, the thresholds and the judges do not change.

- **Scene twins in the training part (sections 5.2 and 5.3).** A scene group whose photos fall onto different devices of the training part is quarantined whole, as a group across parts already was, because the training part is cut by device again (assessment devices, network validation devices, null-test folds). The census records each group's key in the `scene` column. The screening skips photos whose scene has a photo in the common training list, and a larger training list skips the screening photos and their scenes.
- **Positive control (section 8.1).** A judge is informative at 0.2 only with the stego support a decision cell needs: 95 % of the assigned half-A photos matched, from at least 30 devices.
- **Learning curve (section 8.1).** Every curve run must have ended on a plateau; otherwise there is no margin and no rung passes (an otherwise passing rung becomes inconclusive; a failing rung remains a failure).
- **Batches and training records (section 8.1).** Nothing splits a batch; a run that runs out of GPU memory is rerun with a smaller batch for every finalist; if the networks a decision reads were trained with different batches, no rung passes. Every epoch passes every training pair, and a run records the photos it trained on up to its chosen checkpoint apart from the photos it could use.
- **Intermediate rungs (sections 5.2 and 9.3).** Only the registered subdivisions of the original ladder (0.0141, 0.0316, 0.0707, 0.141) can be added, each only when a development record's own bracket requests it. The finalist declaration names the SHA-256 of that record for every added rung; the record is kept in the results archive of its round.
- **Populations (sections 5.1 and 9.3).** FloreView has 46 devices upstream and 42 unit keys in the list. The four lists hold 29,271 paths, and an expansion of the training list is judged from the census. The protocol defines no external cohort.

### Changes in version 3.9

Version 3.9 adds records, reporting and download steps, freezes the full Flickr list and defines two comparisons: the σ check and a standard J-UNIWARD reference. No screening or confirmation result was seen before it. The admission rule, the partition rule, the thresholds and the finalists' judges do not change.

- **Full Flickr list (section 5.1).** The 207-row draft of version 3.8 is replaced by the full list of 8,152 rows (SHA-256 `8686e04a…`, 6,662 contributor accounts, 2,051 models), collected by the rules of version 3.8 with a stricter per-account limit: one model per account, at most two photos per account taken on different days, at most 40 photos per model. Flickr's EXIF service gives no image dimensions, so the census compares the EXIF size of each downloaded file with its decoded size and excludes a mismatch or a missing size as processed. The roster records the new digests; the list is frozen with this version, before screening.
- **Pinned start weights (section 8.1).** The first training run of each ImageNet architecture and input width records the SHA-256 of its weights outside the classification head in `init/MODEL-inC.json`, together with the timm and PyTorch versions and the weight source, and keeps that initial state beside it. Every later run in the same work folder compares its own start with the record and stops before training when they differ; the screening and the main stage each pin their own, and `science_index.py` lists both records. Each `results.json` holds the record as `start`, together with the seed, the CUDA and cuDNN versions and the determinism settings in effect. Jin's SRNet weights keep their fixed SHA-256 check.
- **Exact training lists.** Beside each model, `inputs.json.gz` holds its training, negative and epoch-choice windows and its recipe. The SHA-256 of the uncompressed text equals the `training_identity` hash that was already recorded.
- **Archive contents.** Each result archive is designed to carry the stage status records, a ledger with the start, end and machine of every attempt (the attempt that packs an archive appears there with its start only), the execution package identity, the MnemoCode commit and the operating system, CUDA and cuDNN versions. The server image is pinned by digest. The screening network saves the score of every assessment pair, and the external control saves the scores of its DCTR and GFR ensembles for every test pair. Change lists enter the archive with `CHANGES=1`. By default they stay on the server and the archive holds their SHA-256 list. The reference writer regenerates its lists from the hash-pinned photos and its parameters; v0's writer draws random frame bytes, so its lists cannot be made again byte for byte and are packed with `CHANGES=1` when they must be kept.
- **Denominators (section 9.4).** The final report takes assigned photos from the census and `variants.json`, so a photo without a writer record counts as missing. Writer errors have their own column and count as neither accepted nor refused. Paired support is shown per judge. `final-report.json` also holds the null tests, the learning curve, the secondary and targeted tests, the external control and the rehearsal flag.
- **Completeness check.** `science_index.py` indexes expected families, rungs, detectors, training chains, learning-curve runs, null tests, controls, confirmation records and provenance. It compares the recorded artifact inventory and SHA-256 values and reports failures or inconclusive outcomes. The current index can derive expectations from surviving files. Retain and verify an independent expected-artifact list. [Prelaunch audit](audits/0.1.0.md#aud-011)
- **Figures.** `figures.py` draws ROC curves, the detection excess against the load with its decision bound (the statistical bound with the ROC guard, coverage factor and learning margin, each also in the CSV) and the 2 pp tolerance, validation P_E per epoch, the learning curve, the null-test score distributions, the flow of assigned photos and E by JPEG quality (standard tables only in the plot; nearest-quality estimates are marked in the CSV), and writes a per-device table. Every figure keeps the scope of its decision, all photos or one quality band. Each figure comes with a CSV of the plotted points and an index entry with the SHA-256 of its sources. ROC curves are exploratory; admission uses only the fixed threshold from half B.
- **Download.** `fetch_loop.sh` runs on the laptop. It waits for a stage's archive, then downloads, checks and acknowledges it, and retries until that succeeds.
- **Detectors in the product.** A trained judge may be exported as a local check of an output photo in StegoCode: the network in ONNX with a description of its input preparation, pooling, threshold from half B, evaluated scope, hashes and licences. Before release its window and photo scores must match the Python scorer on public fixtures. The check measures that one detector (section 13).
- **Product equivalence (section 12, step 8).** The admitted load transfers to StegoCode only after a gate. On public fixture photos, `stego-core` with the frozen finalist profile must reproduce the reference writer's coefficient changes bit for bit for the same photo, key and payload. The reference writer accepts hidden records up to 32,768 bits and the product up to 8,192 bits; results for larger hidden records are reported for the reference writer only.
- **σ check (section 4.4).** J-UNIWARD's stabilizing constant σ = 2⁻⁶ comes from its paper and was tuned for the standard algorithm. The screening adds σ = 2⁻⁸ and 2⁻⁴ for three profiles fixed now: frozen1 (the product default), grow1 with loop=8 and the classic full rule, at loads 0.05 and 0.1 (12 additional variants, 118 in all). A σ variant is ranked like any other candidate and can become a finalist; the screening summary also reports each profile beside its σ variants. In the screening network's training mixture a base profile and its two σ variants share one candidate's place, a third of the photos each by hash, so the mixture's make-up per base profile is that of the 22 candidates. σ belongs to J-UNIWARD: the J-MiPOD follow-up of a σ finalist takes its base profile. The product changes σ only after a confirmed result. The reference writer gives the same changes as before for σ = 2⁻⁶.
- **Standard J-UNIWARD in the main comparison (sections 8.1, 9.3).** The main stage includes the standard `full` profile at the same coded loads, using the same training, selection, calibration and admission rules as the other families. It can win and enter the frozen confirmation plan. The optional `reference.py` report compares other families with `full` on the common written pairs of half A at loads 0.05 and 0.1. It reports paired detection-excess differences for B1, D and E using thresholds calibrated on B. This comparison is descriptive. The registered held-out decision is admission under section 9.3. A separate confirmatory claim that a modification improves on `full` requires a prospectively registered paired test plan.
- **Outside this run (section 13).** Two questions need their own protocol: how the program compares with other steganography programs, and how a product performs that writes several candidates and keeps the one a detector scores lowest. Each needs its own held-out photos, detectors trained for the method under test, a measure of useful payload and, for selection, a declared attempt budget and rule. The fixed-profile results of this run cannot be replotted to answer either question.

### Changes in version 3.8

Flickr photos join the inventory as a fourth list, `photos-flickr.jsonl`: public photos under any Flickr licence but All Rights Reserved, with a downloadable JPEG original and a short side of at least 512 pixels, taken as camera originals by their EXIF (Make and Model named; no editor named in Software or the XMP tool fields; the image size equal to the size in EXIF; no scanner). From one account come at most five photos, all of one model; from one model at most 40. They are training, validation and test photos like those of any other source: the census gives them device keys by make and model and assigns those to the parts. The rows carry no digest, so the photo receipt of the first download fixes their bytes, as for IMAGINE. The external test cohort of earlier versions (Flickr photos for testing only) is withdrawn. The list is frozen before screening, its digest in `source-roster.json`; the draft of 16 November holds 207 rows. No screening or confirmation result was seen before this amendment.

### Changes in version 3.7

The deployment inventory is again the 21,119 paths of version 3.5. The 2,969 paths that version 3.6 left out return: 1,039 Photography Blog, 1,219 IMAGINE, 215 ALASKA, ten Unsplash and 486 Commons entries. Their roles are those of version 3.5: Photography Blog is test only, ALASKA and the progressive Unsplash photos form a diagnostic group outside the primary cohort. The roster file still binds each list by its digest. IMAGINE rows carry no digest, so the photo receipt of the first download fixes their bytes and every later stage checks them against it. The external control (section 10) runs on BOSSbase 1.01 and BOWS2 as specified. The 15 November rights review remains part of the historical [source-conditions record](data/README.md#source-conditions). This amendment restores the sources that review excluded. No screening or confirmation result was seen before this amendment.

### Changes in version 3.6

The pre-screening source inventory excludes 2,969 of 21,119 candidate paths. The deployment verifies three input manifests and binds the work directory to their signed-off policy digest. Section 5 gives the preflight limits. The external benchmark awaits a grant or a declared replacement.

### Changes in version 3.5

[AUD-002](audits/0.1.0.md#aud-002) checked the whole-photo evaluation and
admission. Every finding was confirmed and corrected. [Remediation record](audits/0.1.0.md#aud-002-remediation)

Changes to the method:
1. **What the admission claims** (section 9.3). A limited empirical conclusion: the
   admitted payload holds for whole JPEG photos as the listed test devices produced them under the
   listed conditions (the report opens with the table of devices: source set, make, model, photos, IJG
   qualities, bands, sizes and observed JPEG coding modes; no editor's processing). For other cameras, settings,
   processing, recompression or sources the result is unknown, not admitted. No guarantee for all
   cameras is aimed at: no bound from 30-60 devices can give one at 2 pp.
2. **The upper bound** U is the larger of the device bootstrap (as before) and an exact bound for that
   scope: an upper bound of TPR at 2.5 % minus a lower bound of FPR at 2.5 %, over the photos of the
   cohort. *Amended on 14 November 2026 after the review AUD-003 and adopted on 15 November 2026.*
   **The cohort**: of every scene, a group of near-identical photos (the scene hashes of section 5.2),
   one photo per part stands for it, the first in the hash order of its path. It is chosen from the
   census before any score exists, and a representative that failed or was not scored is not replaced
   by another photo of its scene. Point estimates, the threshold on half B, the bootstrap, the exact
   bound, the choice of model and pooling, the learning curve and the network null test all read this
   cohort, so both bounds are about the same E; the other photos of a scene are scored and reported
   descriptively. **The exact bound** is the one-sided bound for the average of unequal success
   probabilities (Mattner and Tasto, "Confidence intervals for average success probabilities",
   arXiv:1403.0229, Theorem 1.2 and Remark 1.8): the Clopper-Pearson bound, except that the lower bound
   at one event is alpha / n and the upper bound at n - 1 events is 1 - alpha / n. Its condition, a
   confidence of at least 3/4, holds (0.975 or more). Plain Clopper-Pearson is not valid when the
   photos' probabilities differ: for two photos it misses with probability 0.02516 at a nominal 0.025.
   Checked: over every configuration of up to 40 probabilities with the values 0, a and 1 (the extreme
   cases for a fixed mean, Hoeffding, Ann. Math. Statist. 27(3), 1956) the bound misses at most at its
   nominal rate, and the paired bound of E held in 0.997-1.0 of 4,000 studies per setting with unequal
   devices (`rehearsal/aud003/average_bound_probe.py`). Before this amendment the exact bound counted
   scenes as units while the bootstrap counted photos, so the larger of two bounds of different
   quantities decided; and before version 3.5 a cell without events had a bound of zero width.
3. **The ROC guard at exactly 1 %** treats ties at the threshold by the randomized test (a tied score
   is flagged with the probability that brings the clean false alarms to 1 % exactly); the bootstrap and
   the exact bound use the same functional. Before, ties could move the guard to a lower operating point.
4. **The learning-curve margin is required**: missing or invalid curve evidence makes every rung
   inconclusive and stops the confirmation. Before, it counted as m = 0. *Amended on 14 November 2026
   after the review AUD-003 and adopted on 15 November 2026:* the twelve curve models (three sizes, two
   seeds, rungs 0.05 and 0.1) are compared on one cohort, the half-A photos that have a clean and a
   stego score from every one of them, and the six models of a rung must have scored the very same
   photos; each run must be the one its name says (its rung, its seed, the size of its training list,
   trained on at least 90 % of it) and must carry the record of the photos it trained on, the same for
   the two seeds of a point; the cohort must hold at least 100 photos and 95 % of the photos
   assigned to half A. Otherwise there is no margin. Before, a photo whose stego score was missing
   for one model stayed in that model's count through its clean score, and the margin could come out
   as zero.
5. **Stego support**. *Amended on 14 November 2026 after the review AUD-003 and adopted
   on 15 November 2026.* Clean and stego scores are compared on the photos that have both. A decision cell whose
   matched photos are fewer than 95 % of the photos assigned to the cohort (capacity refusals, errors
   and missing scores count against it), or come from fewer than 30 devices, is inconclusive. The
   report gives both numbers. Before, every clean photo was compared with whatever stego had been
   scored, so clean photos without stego could supply the false alarms that made E look small.
6. **Coverage of the bound** is checked on development data by a double bootstrap: A's and B's devices
   play the population, 200 same-size studies are drawn from them by devices, each computes its own
   bound; where coverage is below 0.95 every bound is widened, U' = E + f (U - E), f the 95th percentile
   of (truth - E) / (U - E), one factor (the largest) for the development and the confirmation.
7. **Power**: the half-width at the proposed rung is projected to the test by the square root of the
   ratio of device counts (of the band, for a band decided on its own); above 1 pp the conclusion is
   inconclusive unless the test cohort is extended first.
8. **Every band decided on its own gets its own development decision**: the same frozen models and
   poolings, the band's half-A photos, its own statuses, bracket, L*, winner and power; the confirmation
   tests each band's winner up to its L* at 0.05 / (k + 1), the overall decision included.
9. **The full grid** ends exactly at the edge of the visible blocks for all judges alike (before, the
   last row or column could be left out on an odd block count, and judges D and E used a padded
   extent); the last window, when off the chroma grid, takes its chroma as the exact slice of the
   stretched chroma plane.
10. **DCTR and SCA-DCTR read the photo decompressed without rounding or clipping** (judges D and E and
    the screening's DCTR), as DDE Lab's DCTR.m and SCA_DCTR.m and sealwatch's `extract_from_file` do;
    the rounded pixels used before erase the small residuals the features count. The Rust extractor
    equals sealwatch's DCTR and a transcription of SCA_DCTR.m within 3·10⁻⁸ on four public photos.
    *Wording corrected on 14 November 2026 (AUD-003-DOC001):* the transcription follows SCA_DCTR.m line
    by line with one departure, the one sealwatch makes: a residual that lies within 5·10⁻⁶ below a half
    after division by the step is rounded as a half, away from zero, where Matlab's `round` would round
    it down (on an unrounded JPEG plane many residuals are exact halves, which floating point leaves a
    hair below). The comparison is with this sealwatch variant; the Matlab code itself was not run. It
    is made on the extractor's output. The features are stored and read as float32, the extractor's own
    precision: half precision, in which the training features of judges D and E and the screening's
    features were stored before, changed the difference between a window's stego and clean features by
    7 % of its norm at 512 changed coefficients and by 40 % at 8 (random ±1 changes of non-zero AC
    coefficients in seven windows of real photos, `rehearsal/aud003/float16_probe.py`; float32: under
    0.01 %), and judges D and E were trained on rounded features and applied to unrounded ones. This is
    a numerical measurement: what half precision would cost a classifier was not measured.
11. **The null test's network** (section 8.4) chooses its pooling, orientation and threshold on half A
    by the folded error, so that a reversed ordering counts as much as a forward one, and is judged on
    the twin pairs of half B, which chose nothing.
12. **Mode 1 splits the record between the two STC layers half and half** (`split=half`), a rule the
    reader computes without the sender (section 4.2): on 320 records it cost at most 0.2 % more changes
    and distortion than the sender's optimal split, within noise.
13. **v0** is written on half B and the test only, from the pinned MnemoCode commit 73b1890 (the
    steganography branch; the main branch of the 0.2.0 release has no steganography).
14. **The secondary window modes** are fixed (section 9.1): the observed file's own map at the declared
    load 0.05 picks its two windows with the largest sums, the file's score is their larger judge score;
    the privileged diagnostic takes the grid window with the most actual changes and the same window of
    the original (AUC and P_E of these pairs).
15. **The record of the development analysis** is the SHA-256 of `dev-seal.json` (amended on
    13 November 2026 after the review AUD-003; it was the SHA-256 of `admit-dev.json`). The seal lists
    the SHA-256 of `admit-dev.json` and of every other input of the confirmation: the families and
    variants, the census and the scene groups, the stego log, the checkpoints and ensembles of the
    chosen models, the null-test judgement, and the rows of halves A and B in the score files whose
    thresholds the confirmation uses. The confirmation reads the test only when the volume holds that
    hash (`/workspace/RECORDED-dev`) and every sealed input is as sealed; it checks this on every
    start. A mode-2 finalist whose null test (section 8.4) is missing, failed or incoherent is neither
    proposed on development nor confirmed.
16. **The bracket's added rungs** are added per finalist (and per separate band) by `bracket.py` from
    the development analysis; every stage then adds only what is missing.
17. **The control experiment** (section 10) is fixed in code (`control.py`).

Engineering changes with no effect on the method: a worker lost while jobs are still being submitted
returns every unstarted job for the retry; a helper pod whose share was taken over stops writing at once
and marks nothing; the main stage's share markers belong to one list of variants, window completion to
a photo and variant, the CPU judges' and the GPU scoring's completion to the rung list they covered; the
watchdog stops whatever is left of a command's process group; a downloaded photo without a published
digest must also decode fully; `admit.py --stage dev` runs at the end of the GPU stage; `confirm_stage.sh`
is the confirmation and `final_report.py` the report.

### Changes in version 3.4

[AUD-001](audits/0.1.0.md#aud-001) checked the code against this
protocol. Changes to the method:
1. **The finalist of a mode is chosen on development, and only it is confirmed** (sections 8.1, 9.3).
   Before, every finalist went to the test and the program would have taken the one that admitted
   most, possibly per band. Picking the best of several confirmed chains raises the chance of a wrong
   admission above the declared 5 % (up to 14 % with three independent chains). Now, per mode (and per
   band decided separately), the finalist with the largest proposed payload L* on half A is frozen
   before the test is opened; the others are reported from development only.
2. **Informativeness is judged on whole photos** (section 8.1): at load 0.2 on half A, with the full
   grid and the frozen pooling, all three conditions, the 50 % caught at 1 % false alarms included (the
   training code checked only AUC and P_E).
3. **The admission is always decided at 1 % false alarms** (sections 9.2, 9.3). If half B is too small
   for that point (fewer than 1,000 clean photos or 30 device groups), the main CPU stage stops right
   after the census, before any stego. At that point, choose an external test source or record the
   result as inconclusive. The 5 % point is descriptive. Before, the 5 % point could become primary while
   the tolerance was stated at 1 %.
4. **The learning-curve margin** (section 9.3) is measured on whole photos of half A (full grid,
   frozen pooling), on nested training lists fixed by the census: a photo the writer refused stays
   missing instead of being replaced, and the assigned and usable counts are published. A note on the
   rule: a power law with diminishing gains gives the next two doublings d·r and d·r² with r < 1, so its
   continuation never exceeds 2d; the third point checks that the gains diminish, and if they do not,
   the margin is d·(r + r²) with the observed ratio r ≥ 1.
5. **The 1 % threshold** is the largest attainable order statistic: exactly ⌊0.01·n⌋ clean photos lie
   above it when there are no ties (before, one attainable rank was lost and the point was stricter
   than named).
6. **Screening photos never overlap the common training list** (section 5.3): if the training part is
   short, there are fewer screening photos, and the counts are published.
7. **The training-free tests score only development photos** (halves A and B) during preparation; the
   test photos only at the confirmation (section 8.2).
8. **The J-UNIWARD agreement figures are corrected** (section 4.3, table): the relative difference is
   2·10⁻⁸ in the median and at most 4.2·10⁻⁷ (the float32 output's precision), now checked at every AC
   site of crops of 4 photos: zeros, ones and |q| ≥ 2 alike (before, only |q| ≥ 2 had been compared,
   while several candidates also change zeros and ones).
9. **The null test's folds** are stated exactly: four folds by device, trained on three, scored on the
   fourth (section 8.4).
10. **The null test at load 0.05 runs on every screening photo, not on the first 500** (section 8.4),
    pending protocol freeze. A simulation of the criterion for a
    correct implementation (the ensemble cannot tell the kinds apart; `rehearsal/admit/null_power.py`,
    100 runs per setting) failed it in 10–30 % of runs on 500 photos, depending on how strongly the
    votes of a pair's two windows agree, and in at most 1 % from 1,000 photos on. A false "the
    implementation is wrong" would stop mode 2. Cost: about 100 more CPU hours of hidden-record solves.

Engineering changes with no effect on the method (section 6): results are bound to the code, the
census and the shard count, and a run stops on a mismatch; helper pods have deadlines and the first
pod takes over a share whose pod never started or went silent; training runs under an outer watchdog
(time and progress) that also stops blocked data loaders; the GPU stage is complete only with the
learning curve and the null-test networks; the downloaded archive holds every result with a manifest
of SHA-256 sums, and the download is acknowledged by the archive's hash; Jin's weights are checked
against their SHA-256 before loading; Cb and Cr use their own quantization tables; the file-structure
check allows only the size and offset fields of an MPF index and no ICC change; downloads without a
published digest must be complete JPEG files; one photo in 50 goes through a JPEG file written by
libjpeg before its record is read back.

### Changes in version 3.3

1. **The full set of judges for all four finalists** (sections 8.1, 9.3, 11–14). The two GPU phases of
   version 3.2 were dropped because the cheaper screening phase could discard a stronger finalist. A finalist slightly worse for judge B could be better against C, D and
   E and admit more, and it would have been dropped before the full check. The cost estimate is
   recomputed: on the order of $480–700. If the GPU pilot shows an excessive price, the programme is cut
   deliberately and the cut is recorded in the protocol.
2. **Judge B retains its colour channels.** This choice is provisional until the protocol is frozen
   (section 8.1).
3. **The null test's classifier** (section 8.4): a 4-fold cross-validation by device, so that every
   photo is scored, and P_E at the ensemble's own threshold. The former variant (a quarter of the
   devices, and a threshold tuned on them) understated P_E and, with 500 photos, would have failed a
   correct implementation about half the time (found in the rehearsal). The criterion takes the folded
   error min(P_E, 1 − P_E); otherwise a classifier separating the kinds the wrong way round would pass
   (found by the review).
4. **Scene twins** (section 5.2) are wired into the standard census: the perceptual hashes of all
   photos are computed before it (found by the review; the step was not called before).

### Changes in version 3.2

1. **The monotonicity assumption** is stated (section 9.3): if a rung is not admissible, neither is any
   rung above it; the bottom-up test rests on this.
2. **Per-rung fine-tunes with a stopping rule** (section 8.1): the same plateau on half A as the main
   training, and an epoch limit; a judge that did not reach the plateau gives "inconclusive" at that
   rung. A weakly fine-tuned judge would err in the dangerous direction.
3. **Clean windows without changes in training** as negatives with weight 0.5 (section 7); the
   limitation in section 13 is removed.
4. **Judge B sees luminance and colour** (section 8.1). This choice is provisional until the protocol is frozen.
5. **GPUs in two phases** (sections 8.1, 11, 12): first one judge B per finalist and the choice of the
   winner of each mode, then the full set of judges on the winners only. This plan is provisional. The cost estimate was updated.
6. **The choice of pooling and of intermediate rungs** is fixed by a rule in advance (sections 9.2,
   9.3).
7. **Learning-curve margin**: a third point, 2,500 photos, and a power law; the larger of 2d and the
   extrapolation is taken (section 9.3). It is still a heuristic.
8. **The second pass holds the counts of the |q| classes** at every DCT mode (section 4.3). The former
   balancing of moves up to the |2|-|3| boundary moved the imbalance to the threes. The writer prints
   the expected shift per round and the actual one after the coder **[done]**.
9. **Mode 2's hidden record** (section 4.2): the solver takes a uniformly random solution, at most 4 KiB
   **[done]**. A new deniability condition: the coin and the solver's random bits come from the system's
   random generator and are derived from no password.
10. **Null test** (section 8.4): two decoy loads, χ² of the directions and a DCTR classifier in the
    screening stage **[done in code]**; a convolutional network on "with hidden – without" pairs.
11. **Screening** (section 4.4) **[done in code]**: windows, device split, ensemble; plus a ranking by
    one convolutional network on a mixture of candidates, which is also the GPU pilot.
12. **The capacity refusal rate and the number of fine-tune epochs at every rung** in the report
    (section 9.3).
13. **Measurements on four photos** instead of one (section 4.6).

### Changes in version 3.1

1. **Judges and level** (section 9.3). The Bonferroni correction over judges is removed: a rung is
   admitted only if every judge passes, and such a test holds its level by itself. Within a mode, a
   correction for the number of quality and size bands is added. The bottom-up test of rungs until the
   first failure stays, with a reference to the fixed-sequence principle.
2. **A false-alarm corridor** in both directions (section 9.3): the actual rate on the test must lie
   within 0.5–2 %, otherwise "inconclusive"; a too strict threshold is the more dangerous case. Next to
   it, the share caught at exactly 1 % from the ROC curve.
3. **The 2d margin is a heuristic** outside the 95 % statement (section 9.3).
4. **DCTR on the full grid** and a fourth judge, **SCA-DCTR** (sections 8.1, 8.3).
5. **Deniability of mode 2 is computational, under the listed conditions** (section 4.2); the null test
   uses the same decoys and sites, only the directions differ (section 8.4).
6. **Coverage of the intervals** of the device-clustered bootstrap is checked on development data
   (section 9.3).
7. **The second pass** balances expected flows, not actual ones; actual flows and the imbalance per
   round go into the report (section 4.3).
8. **STC parameters** are chosen with the screening detector as well, not only by the number of changes
   (section 4.5).
9. **Candidates are compared on common photos**, refusal rates are published (section 4.4).
10. **J-MiPOD** is a competitor with comparable published results, not "no worse" (section 4.3).
11. **A caveat on the JIN weights** (section 8.1).
12. **Preliminary measurements** on one photo (section 4.6).
13. **A comparison of data volume** with published sets in the report and the paper (section 9.3).

### Changes in version 3.0

1. **New goal** (section 2). For each mode, find the largest payload at which the best trained
   detector catches photos with a record at most 2 percentage points more often than it raises false
   alarms on clean ones, with 95 % confidence. The 2 pp threshold used to serve only for comparing
   methods; now it is also the tolerance for the admitted payload (proposed on 11 November). Comparing methods becomes secondary.
2. **Two program modes** (section 4.2). "Maximum capacity": ternary ±1. "With decoy": a binary code
   for the decoy, and the direction of each change carries a second, hidden record. The user chooses
   the mode; each mode is measured separately.
3. **keep2 is no longer the main rule.** It was chosen for convenient addressing, not by measurement,
   and it is the tightest for the new goal. The rule for zeros and ones is chosen by screening (section
   4.4) from seven candidates; keep2 stays as the old baseline.
4. **Cost adjustments** (section 4.3): cost multipliers for moves through zeros and ones, costs by
   block composition, and a second pass that balances the flows between |0|, |1|, |2| and |3| at every
   DCT mode. The reference writer has them **[done]**.
5. **A payload ladder** instead of fixed sizes: 0.01, 0.02, 0.05, 0.1, 0.2 bits per non-zero AC
   coefficient, refined between neighbouring rungs (section 9.3).
6. **Screening of candidates on CPU** (section 4.4) before renting GPUs; neural networks are trained
   only for the finalists.
7. **Judges** (section 8.1). The payload decision is made by detectors trained on files of the
   complete final algorithm: EfficientNet-B4, SRNet started from the public JIN weights, and DCTR with
   an ensemble. An analyzer built into the program (the guard) is never a judge.
8. **A margin for a stronger adversary** from the learning curve (5,000 against 10,000 photos) is
   subtracted from the tolerance (section 9.3).
9. **One confirmation** on the sealed test, with rungs tested in order from the bottom up (section 9.3).
10. **v0, UERD and J-CRFW** take no part in neural-network training (sections 4.1 and 4.3); v0 stays
    in the targeted tests as a historical baseline.
11. **Training uses 10,000 photos of the training part**, not 8,000 including halves A and B **[done
    in code]**.

Postponed to a second run **[later]**: the "navigator" (shaping the embedding against the built-in
analyzer) and "best of N". Both are tested the same way, by judges trained on windows reconstructed from the reference writer’s coefficient changes.

### History of versions 2.x

Below are the changes of versions 2 to 2.5 after the reviews of version 1, unedited. Where they
disagree with the list above, version 3.0 applies.

Confirmed errors in version 1 and what was done about them:

1. **The "as an adversary would choose" windows were taken from the original**, used the writer's
   knowledge for ±1 (the solved multiplier λ, i.e. the record size), and were then added to the full
   grid. A blind adversary has none of this. Now the primary test is the full grid only; window
   selection from the observed file is a separate analysis; windows from the original and from the
   actual changes are a labelled diagnostic with privileged information (section 9). **[before launch]**
2. **The message and STC matrix seed depended on the variant's position in the batch**, so after a
   resume the same variant got a different message. Now the seed is derived from "photo path +
   variant name + purpose"; standalone, batched and resumed runs must give identical changes
   (section 6). **[before launch]**
3. **There was no read-back check for ±1.** Now the writer, after embedding, extracts the message
   with the same STC from the reconstructed coefficients and compares it bit for bit. **[before launch]**
4. **Photos without extra windows were dropped from the test**, and stego files were not compared with
   their own originals. Now the test cohort is fixed in advance and denominators are published at
   every step (section 9.4). **[before launch]**
5. **Epoch, pooling and thresholds were chosen on the same photos, and training computed metrics on
   test windows.** Now the scheme is A → B → test (section 5.3), and test scoring is removed from
   training. **[partly done: the A/B split is in the code and the epoch is chosen on A; thresholds on
   B, stego scoring on A and removing test scoring are before launch]**
6. **AUC and P_E mishandled tied scores**: AUC depended on record order, and P_E could pick an
   unreachable threshold. Being fixed (section 9.3). **[before launch]**
7. **The targeted tests turned "not applicable" into −1 and mixed such photos with the rest; the
   RJCA-like test used one internal threshold for quality 99 and 100.** Being fixed (section 8.2).
   **[before launch]**
8. **The control experiment was matched wrongly:** the published SRNet numbers come from images
   resized to 256×256, not 512×512; EfficientNet is not SRNet; GFR is not SCA-GFR. Redone
   (section 10). **[before launch]**
9. **Training conditions differed between families** (J-CRFW trained on 4,000 photos, the others on
   8,000), and the curricula started at different loads. Now there is a common training photo set
   and a common curriculum with a high load (section 8.1). **[before launch]**
10. **One physical VISION device got two keys** in different sets, and 44 photos were listed twice.
    Fixed. **[done]**
11. **The luminance quantization table was taken as `qt[0]`** without checking that luminance uses
    it. **[before launch]**
12. **File structure was recorded but did not decide admissibility.** A list of allowed differences is
    introduced (section 6). **[before launch]**
13. **The document disagreed with the code** (share of threshold photos, number of photos).
    Synchronized in this version.

Changes in version 2.1 after the review of version 2:

14. **No head start at initialization.** Version 2 started every family from the control experiment's
    weights, trained on classic J-UNIWARD, which gave the J-UNIWARD detector a head start. Now every
    family starts from the same ImageNet weights, chosen in advance; the control experiment's weights
    are not used for initialization, and the choice does not depend on its outcome (section 8.1).
15. **The primary tests are counted honestly:** there are five, not three, and the Holm correction
    covers five (section 9.3).
16. **A second seed is mandatory for v0 too**, since v0 is part of the primary comparisons
    (section 8.1).
17. **Scene twins are grouped before the split**, not removed from the test after the fact
    (section 5.2).
18. **The control experiment's success criterion** no longer relies on published numbers: with
    fine-tuning from the JIN weights they are context only (section 10).

Changes in version 2.2 following review of version 2:

19. **A common training set for v0 too**: v0 trains on the same 8,000 photos as the ±1 families
    (section 4.4). The sets actually used differ because of refusals; paired comparisons use only
    cases successful for both methods, with a separate refusal table.
20. **"Converged" does not mean "learned".** A detector informativeness criterion on the positive
    control is fixed in advance (section 8.1). The GPU-stage launcher still passes the old 8/6 epochs
    and a family time budget; wiring the new mode is **[before launch]**.
21. **The extraction check runs after re-reading the saved result**, not on the encoder's in-memory
    result (section 6).
22. **A sufficiency rule for calibration data** at the 1 % threshold, and a table of A, B and test
    sizes before training (section 9.2).
23. **BOWS2 is available** through a TU Dresden mirror; the control experiment returns to the original
    SRNet protocol (section 10).
24. **Small clarifications:** photos with a short side under 512 pixels are outside the primary cohort;
    unambiguous refusal statuses; a fixed batch size instead of splitting; the exact network input
    formula.

Changes in version 2.3 following a second review:

25. **The ImageNet start is checked in the pilot**, and a fallback start in case of failure is declared
    in advance and is the same for every family (section 8.1). The JIN weights are not neutral
    either: they are pretrained on detecting J-UNIWARD in ImageNet images, so they are excluded along
    with the control experiment's weights.
26. **Scene twins**: the earlier connected-component rule could merge everything into one cluster.
    Now the device split stays primary, and scenes that land in different parts are quarantined whole
    in every part (section 5.2).
27. **"Not weaker"** in the control experiment is tested against a margin fixed in advance, not by the
    absence of a significant difference (section 10).

Changes in version 2.4 (review clarifications):

28. **Hypothesis testing is fully defined**: two-sided tests, how p-values are obtained with
    clustering by device, the practically meaningful difference, no choosing a seed by the test
    (section 9.3).
29. **Size units** are defined explicitly (section 4.4).
30. **Resuming training**: an interrupted training run starts over; identical cases after a resume
    concern stego, not the optimizer state (section 8.1).

Changes in version 2.5 (while preparing the code for the final version):

31. **The high load is 0.2 bits per non-zero AC, not 0.4.** Under keep2 the sites are only |q| ≥ 2,
    clearly fewer than all non-zero coefficients. Measured on 4 photos (quality 95 and 100,
    0.26–5 MP): 0.4 fits none (the coder reports "Infeasible"), 0.3 fits two, 0.2 fits all four (about
    0.31–0.36 bits per eligible site) (section 4.4).
32. **The practical-importance threshold** is defined in section 9.3.

This revision also recorded flagging of files processed by editors, a file-structure check, checks of J-UNIWARD and UERD against conseal, and training to convergence with automatic batch splitting. See [census](#52-census), [writer checks](#6-pipeline-checks-and-reproducibility), [cost functions](#43-cost-functions-and-adjustments) and [detectors](#8-detectors).

<a id="implementation-review-15-november-2026"></a>

## Appendix B. Implementation review, 15 November 2026

The following review of the preceding version refers to execution package `1405046c9a67e1a3898ba787ffdf6cae1c0401087d5b812de42de754a5645d0a`. The package is a screening input. Main-stage manifests are generated from the screening results. The [revision history](#appendix-a-protocol-revision-history) records those changes. Version 3.6 supersedes its data inventory and external-control availability. There is no full-cohort confirmation result.

| Component | Implementation and evidence limits |
| --- | --- |
| Screening | The screening inventory has 106 cases before the σ check and 118 with it, including the decoy null controls. The CNN pilot ranks mode-1 J-UNIWARD profiles at load 0.05 on common assessment photos. Mode 2 and the J-MiPOD follow-up use DCTR ranking. Common support is computed per cost model and load. Four finalists are a planned output. The J-MiPOD follow-up manifest and the final lists must be generated at the prescribed handoffs. |
| Research writer | Modes 1 and 2 evaluate coefficient changes from the reference writer. Read-back uses the supplied seed and layer lengths. Approximately one in 50 paths additionally exercises JPEG serialization. The reference hidden slot has a 32,768-bit ceiling and reserves 64 free directions. The product framing, independent discovery of layer lengths, and a formal deniability argument have separate acceptance requirements. For v0 the stage invokes the pinned production CLI and validates the changes. Its writer journal does not record a separate CLI extraction for every output. |
| Detectors | Production B1/B2 use colour EfficientNet-B4 with seeds 1 and 2. The timm ImageNet configuration is `efficientnet_b4.ra2_in1k`; since version 3.9 the first run records the digest of the initial weights and keeps their state, and every later run must start from the same weights. C uses the pinned Jin checkpoint on luminance. Stage 2 starts at its parent's best checkpoint and shuffles eligible window rows pooled across loads. The strongest B seed/checkpoint is selected per target rung on A. D/E use the recorded training cap. A fresh run defaults to 10,000, or uses 5,000 if the prescribed incremental-cost estimate exceeds USD 30. |
| Mode-2 and external controls | CPU screening reports the fixed-profile null verdict. A successful process exit alone cannot satisfy this scientific check. Review that verdict before advancing mode 2. Main admission requires the classical null result at both loads and the selected family's neural null result. The external control's completion flag records availability of network results at both qualities. Inspect the learning and non-inferiority outcomes separately. The small CPU rehearsal uses substitute networks, relaxed thresholds and no external control; the full run includes it (version 3.7). |
| Independence and prior access | The held-out quantity is the confirmation **outcome**. Some devices and data sources are identifiable from the split rules. The historical exposure register has gaps: three previously scored corpus images were traced by byte identity outside its path matches. None is known to be in the final test. An older run has no retained per-image roster. Reconcile known contacts by content and scene, publish the unresolved scope and quarantine suspected test overlap before confirming. |
| Public record | Freeze the protocol, candidate and decision rules before scientific screening; record pilot exposure and any departures. After screening record the finalist manifests and the pinned writer's STC settings. Before evaluating held-out outcomes, externally timestamp the development seal and effective runtime configuration, including model/checkpoint identities, thresholds, pooling, caps and every rehearsal override. Keep dated amendments. A local SHA-256 alone has no independent timestamp. |
| Interpretation | The interval assumes independent scene representatives for its fixed-threshold exact component. Residual dependence between representatives can violate this assumption. The device bootstrap and projected precision do not certify independence or achieved coverage in a new population. The conclusion concerns the detectors, conditions and tested rungs in each mode. It supplies no single-image guarantee. |
| Reports and preflight | Since version 3.9 the writer table starts from census-assigned counts and shows missing records, refusals, writer errors and matched support per judge separately; the final-report JSON carries the rehearsal flag and the side results. The JSON alone does not attest to production settings. Attach the effective settings and underlying admission records to any public result. Examine the publication copy for absolute paths, hostnames, provider instance identifiers and other machine-specific metadata. Retain the original evidence privately. Review provider terms before enabling automated retrieval or ML use. Keep photographs and third-party initial weights outside the public source distribution. |

The seven-photo rehearsal uses separate public fixtures. Its scores do not enter
selection, admission or confirmation. The historical package and restart checks
are recorded in the [AUD-008 follow-up](audits/0.1.0.md#aud-008-remediation).

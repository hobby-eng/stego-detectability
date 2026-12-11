# Whole-photo JPEG steganalysis methodology

This November 10, 2026 literature review covers steganalysis of full-resolution JPEG photographs. Smartphone JPEGs motivated the original experiment. It assumes the detector knows the embedding algorithm and can train on its outputs. Section 8 records the proposed design at the time. The later protocol defines the operative study plan. [JPEG protocol](../../studies/jpeg/PROTOCOL.md)

How the sources were read. Full text (author PDFs) was read for [Ker06], [Ker08], [Ker13], [KP12], [LK12], [PK15], [Ker17], [TF18], [YBFG19], [YBKF20], [SF15], [DSHCF14], [MiPOD], [CSF17], [YDF22], [TEP], [BAG], [Chaumont], [Ruiz21], [KSF14], [BF-RJCA], [BF-QF]. For the others only the abstract, the dataset page or the bibliographic record was read; this is marked where they are used. HAL (hal.science) and the ACM Digital Library refused automated access, so the ALASKA#1 and ALASKA#2 organiser papers were not read; their setup is taken from the winners' papers [YBFG19], [YBKF20] and the official site [ALASKA].

## 0. Findings

- The search identified no CNN steganalysis study on complete 12–48 MP photos. The largest images in the size studies read are 2000×2000 [TF18] and at most 1024 px on a side in ALASKA#1 [YBFG19]. Everything below at phone scale is extrapolation, and the protocol has to measure it.
- One established approach is to train a tile detector on 256/512 crops, run its convolutional front end over the whole image, and pool. Pooling is done over feature-map moments (mean, variance, min, max) with a small classifier retrained on full-size images ([TF18], [YBFG19]), or over per-tile outputs as in pooled steganalysis ([Ker06], [CSF17], [YDF22], [TEP]).
- Training on windows where each algorithm makes its changes follows work on selection-channel-aware detection. Detectors that focus on the elements with the highest change probability (tSRM [DSHCF14]), or are fed the change-probability map (maxSRM [DSHCF14], SCA features [DBF16], SCA-CNNs [Chaumont]), beat detectors that ignore it. The adversary can estimate that map from the suspect image itself with little loss [SF15]. It must be done so that the test-time window choice never looks at labels (section 4.3).
- The studies examined embed payload into each tile with its size scaled by the square root law ([TF18], [YBFG19]), so tiles carry a "typical" share of changes. A fixed record embedded in a whole photo puts most of its changes in a few textured windows. Training windows should therefore be cut from whole-photo stego made by the real program.
- Square root law: for a fixed record, the keyless adversary's KL divergence falls roughly as c²/N, where c is the number of changes and N the number of usable coefficients. Bigger or higher-quality photos help; density mainly changes c (section 5). This holds only "all other things being equal" and is unproven for adaptive embedding against a knowing attacker [Ker17].
- Cover-source mismatch is the dominant real-world factor ([Ker13], [KSF14]). An analyst with covers from the same device model and processing pipeline can reduce source mismatch. Evaluate detectors on both familiar models and held-out devices.
- Report per photo: P_E, FA50 (false alarms at 50 % detection), MD5, AUC and wAUC, with confidence intervals from resampling photos (pairs kept together, clustered by device). Thresholds come from validation covers only [PK15]. Measuring a false-alarm rate p needs on the order of 5/p cover photos [PK15].

## 1. Pooled steganalysis: combining evidence from many windows (Ker)

- Ker posed pooled steganalysis as combining single-object detector outputs into one decision for a set. Three poolers were analysed: the sign test (count positives), the average of the detector statistic, and a generalized likelihood ratio test (GLRT) [Ker06] §3. Experiments with tens of millions of attacks showed reliable detection of tiny proportionate payloads [Ker06] abstract.
- Results that matter here [Ker06] §3–4:
  - Averaging was generally the best of the three at the sizes tested. The GLRT is expected to win for very large N.
  - Against the sign test and the GLRT at larger payloads, the embedder's best strategy is to concentrate. Spreading thinly is best only at very small rates.
  - Once detection works, false positives fall very fast with a few extra observations.
  - Weakness: a small systematic bias of the per-object detector on a given cover source floods pooled detectors with false positives. Calibrate on covers of the right type. The bias cannot be told apart from thin, uniform spreading [Ker06] §4.2.
- Ker [Ker08] §2 notes that most JPEG steganalysis aggregates over 8×8 blocks as if they were independent. Such a detector is a pooled detector over regions of one image and obeys batch capacity laws. This is the formal link between window pooling inside one photo and batch pooling over many photos.
- With a model of the detector output, the most powerful pooled test is a likelihood ratio in the form of a matched filter: a weighted sum of outputs, with weights equal to the expected shift each object would show under embedding [CSF17] eq. 3. For a single photo, this means weighting each window's score by how much that window is expected to react to embedding.
- Modern detector-informed pooling [YDF22]:
  - A correlator weights outputs by an estimated shift, obtained by re-embedding the image at hand. A likelihood-ratio pooler won for bags up to 16. A "tag" detector won for larger bags. Max pooling performed very poorly when payload was spread.
  - The authors also argue the reverse case: their networks already average-pool in the last layer, so if averaging were not the best pooler, tiling an image and learning how to combine tile outputs would give a better single-image detector [YDF22] §4.3.
  - Learned poolers that work for any bag size and payload (Transformer Encoder Pooler) beat analytic ones [TEP].
- Content-adaptive embedding over a merged bag ("image merging sender") lets the cost function decide allocation [CSF17]. Content-adaptive embedding over a whole photo is the same situation within one image: changes land unevenly across windows.

## 2. Whole-image inference with CNNs trained on 256/512 crops

- GPU memory limits training to small tiles (256×256 or 512×512); multi-megapixel images do not fit even one per batch. Resizing before detection destroys the stego signal [TF18] intro.
- Arbitrary size by pooling:
  - A global pooling layer (global average pooling, spatial pyramid pooling, or a statistical-moments extractor) feeds a fixed-size vector to the classifier, so any input size works ([Chaumont] §1.1.4; SPP in [Zhu]).
  - Tsang & Fridrich [TF18] fed mean, variance, min and max of the last feature maps to the classifier. They trained the front end on 256 tiles, then retrained only the fully connected part on moments from larger images (TRIP). In a second variant they also fine-tuned the front end, by curriculum, to the lower change rate of the larger image (RTRIP).
  - Results: almost no loss from 256² up to 1024². At 2000² there was no loss for LSBM with RTRIP, but WOW's error rose from 0.093 to 0.185 [TF18] Table 4. A size-independent detector trained on random-size crops matched the fixed-size detectors.
  - For the content-adaptive WOW, scaling payload by the dataset-average square root law did not keep detectability constant. The authors note that payload scaling for adaptive schemes should be per image [TF18] Experiments.
- Practice in ALASKA [YBFG19] §2:
  - Training: an SRNet tile detector per JPEG quality, trained on 256² tiles. The front end then produced 4×512 moments from images of arbitrary size, and an MLP was trained on them.
  - Training on double payload first, then base payload, was needed for convergence.
  - The cover–stego pair constraint in minibatches mattered.
- Tiling with max, mean or percentile pooling over per-tile scores is the alternative. [TF18] calls fusing tile outputs a plethora of new problems: dependencies between tiles and non-Gaussian outputs. Its own results favour moment pooling inside the network. In batch work, the average pooler is a strong baseline and max pooling is poor when payload is spread ([YDF22], [TEP]). Percentile or top-k pooling has no direct published comparison that I could find. It is a reasonable middle ground when changes are concentrated (unverified, test it).

## 3. How published work trains detectors when the message is sparse in a large image

- Scale the payload with tile size by the square root law, so tiles look "equally hard" (ALASKA#1 [YBFG19] §1; [TF18]). In ALASKA#2 the payload was also set per image by content, lower for smooth images and higher for textured ones, averaging 0.4 bpnzac [YBKF20] §III.
- Curriculum: train at a larger payload or change rate first, then fine-tune down ([TF18]; [YBFG19] §5; Chaumont also cites transfer and curriculum as standard [Chaumont] §1.3).
- Diversified payload: when the payload size is unknown, train on a uniform mixture of payloads (Pevný, as summarised in [SF15] §6.2).
- ImageNet-pretrained networks fine-tuned for steganalysis beat purpose-built CNNs trained from scratch on ALASKA#2. Avoiding stride and pooling in the first layers helps [YBKF20] abstract.
- The search found no study that selects training windows from the actual changes in a full image containing a fixed-size record.

## 4. Training on the windows the algorithm actually uses

### 4.1 Evidence for selection-channel-aware detection

- The game is explicit in [Ker13] §3.6: "if the embedder always hides in noisy areas, the detector can focus their attention there".
- Evidence that focusing on high-probability elements helps:
  - tSRM computes rich-model features only from the t % of pixels with the highest change probability [Tang14], as described in [DSHCF14] §I.
  - maxSRM accumulates change probabilities into the co-occurrences and beats feature sets that ignore the selection channel. Over-adaptive schemes were more vulnerable than schemes that spread changes evenly [DSHCF14] abstract.
  - In JPEG, SCA features add a bound on the expected distortion to the histograms, with the largest gains at small payloads [DBF16] (abstract only).
  - SCA-YeNet and SCA-SRNet feed the change-probability map into the first layer [Chaumont] §1.5.2.
- Theory: for MiPOD's Gaussian model, the omniscient warden's deflection is sqrt(2 Σ σ_n⁻⁴ β_n²). By Cauchy–Schwarz, a warden who ignores the change rates β_n always does worse [MiPOD] §III, eqs. 11–12. The sum is additive over elements, so evidence per window is Σ_{n∈w} σ_n⁻⁴ β_n², and evidence is concentrated where β² I is large under this model. J-MiPOD applies the same model to JPEG [JMiPOD] (record only).
- Estimate the selection channel per algorithm. J-UNIWARD [JUNI], J-MiPOD and J-CRFW have different β maps, so each needs its own window ranking and its own detector.

### 4.2 The adversary estimates the change map from the suspect image

- Content-adaptive changes are subtle, so the change probabilities computed from the stego image are close to the true ones. In Sedighi & Fridrich's tests, the difference between the omniscient warden (map from the cover) and the payload-informed warden (map from the stego) was negligible. A wrong payload guess costs little, and an imprecise map is better than none [SF15] abstract and §7.
- Re-embedding is available to any Kerckhoffs adversary:
  - ATS builds a training set from the test images by embedding once and twice with the known algorithm [ATS] (abstract).
  - The correlator pooler estimates each image's expected detector shift by embedding into it [YDF22] §4.1.
  - For a naive content-adaptive LSB-replacement scheme, knowing the change probabilities improved the weighted-stego (WS) detector (Schöttle, Korff, Böhme, as summarised in [SF15] §1). This is directly relevant because MnemoCode uses LSB replacement.

### 4.3 Window selection and label independence

Three window-selection rules, all applied per algorithm:

| Rule | How windows are chosen | Use |
|---|---|---|
| R-oracle | Rank windows by the actual number of changed coefficients (diff of the stego against its cover); take the cover window at the same place. | Training option and upper bound only. At test time it needs the labels and the key, which no real warden has. |
| R-SCA | Rank windows by expected change mass computed from the image itself: Σ β̂ over the window, or Σ β̂² Î in the MiPOD form. Run the same code on covers and stegos. | The realistic Kerckhoffs warden. Use it for training and at test time. |
| R-uniform | All aligned windows, or a random subset. | The "indifferent" baseline and the literature default. |

- Training pairs must share the location: the cover window is cut from the same place as the stego window. Otherwise the detector learns "which content the selection rule prefers" instead of the stego signal. Pairing also gives the pair-constraint benefit [YBFG19] §2.3.
- At test time a photo's window choice must not depend on its label. Only R-SCA and R-uniform qualify. A detector trained on R-oracle windows must be evaluated with R-SCA or R-uniform windows.
- Report three gaps: R-oracle vs R-SCA (what the key hides), R-SCA vs R-uniform (selection-channel gain), and window-level vs whole-photo results (what pooling recovers).
- The next calculation is specific to the historical MnemoCode model and rests on the stated assumptions. The password-keyed candidate set is pseudo-random. Without the key, the expected change probability of an eligible coefficient is f × p_i, where f = d·m / N_e (d = density, m = message bits, N_e = eligible coefficients) and p_i depends on cost. A keyless warden can estimate β̂ by running the released program on the suspect photo with many random passwords and averaging the change maps. This is a Monte-Carlo version of [SF15] and [YDF22]. The key hides the factor f, not the shape of the map.

## 5. Square root law (SRL): what it predicts for a fixed record in bigger photos

- Statement: for imperfect steganography, secure payload grows as √n of the cover size n. For a fixed payload, detectability falls as the cover grows. The experiments in [Ker08] cropped covers to different sizes, deliberately not downsampling, and found this for spatial and JPEG (nsF5) embedding.
- From the KL expansion D ≈ (n/2) β² I [Ker13] eq. 2: with c changes spread over n usable elements, β = c/n, so D ≈ c² I / (2n).
- Caveats:
  - The law applies to embedding changes, not raw bits. With syndrome coding it becomes about √(n log n) [Ker08] §5.
  - It holds only "all other things being equal". Image content, saturation, prior compression and processing also move detectability, and resizing changes the statistics [Ker08] §5; [Ker13] §2.3.
  - For adaptive embedding against a knowing attacker, the SRL is only conjectured, and the 2008 experiment has not been repeated for modern adaptive steganography [Ker17] §1, §6.
  - Wet (never-changed) elements drop out of n [Ker17] §6. For MnemoCode, n is the count of luminance AC coefficients with |q| ≥ 2, not the pixel count.
- Prediction for MnemoCode (using the preceding approximation and the rate–distortion bound c ≥ N·H⁻¹(M/N) quoted in [Ker08] §5, with N = d·m candidates and uniform costs):

  | density d | min changes per message bit, c/m = d·H⁻¹(1/d) | (c/m)², relative KL for fixed m and N_e |
  |---|---|---|
  | 2 | 0.220 | 0.048 |
  | 4 | 0.167 | 0.028 |
  | 8 | 0.137 | 0.019 |
  | 16 | 0.117 | 0.014 |
  | 32 | 0.103 | 0.011 |
  | 64 | 0.092 | 0.008 |

  - For the keyless warden, D ∝ (c/m)² · m² / N_e. Doubling the record makes D 4× larger. A 4× larger N_e (e.g. 48 MP vs 12 MP at similar statistics) makes D 4× smaller. Density 64 vs 2 makes D about 6× smaller.
  - A key-knowing (oracle) warden sees D ∝ c² / (d·m) instead, so it gains the factor 1/f = N_e / (d·m).
  - Real costs are non-uniform, so c is above this bound and changes cluster. That is exactly why window-level measurement is needed.
  - Use this table to choose the record-size grid and to plot results against the root rate c/√N_e. Ker suggests reporting payload in bits, or changes for adaptive coding, per square root of the cover size [Ker08] §5.

## 6. Cover-source mismatch and the ALASKA lessons

- Cover-source mismatch (CSM) is the single most important factor in practice, ranging from mild to catastrophic, and hard to predict from feature properties [KSF14] abstract.
  - Mitigations: train on a mixture of sources, or keep a bank of per-source detectors and pick the closest [KSF14].
  - Ker et al. warn that a "representative" heterogeneous training set guarantees mismatch anyway [Ker13] §3.2.
  - Giboulot et al. separate source difficulty from source inconsistency [GCBB20] (record only, not read).
- ALASKA#1 setup [YBFG19] §1:
  - Covers: RAW photos developed with random demosaicking, resizing by 0.6–1.3, smart crop to 512–1024 px, sharpening, denoising and micro-contrast. JPEG quality was drawn from a Flickr-derived prior over 60–100.
  - Stego: four schemes mixed, payload scaled with size by the SRL.
- ALASKA#1 lessons [YBFG19]:
  - A separate detector per JPEG quality.
  - Quality 99–100 was handled by the new reverse JPEG compatibility attack (RJCA).
  - Higher qualities gave more false alarms.
  - The ranking set held only about 10 % stego.
  - 400 ranking images made from decompressed JPEGs instead of RAW caused a measurable CSM loss.
  - Extremely noisy images (high ISO with heavy sharpening) are essentially impossible to steganalyse.
  - Curriculum and pair constraint were needed.
- ALASKA#2 [YBKF20], [ALASKA], [Kaggle]:
  - About 80,000 RAW images from more than 40 cameras, including smartphones.
  - Training set of 75,000 covers (25,000 for each of QF 75, 90 and 95), each with J-UNIWARD, UERD and J-MiPOD versions, so 4×75,000 images [YBKF20] §II–III; 512×512 images [ALASKA].
  - Per-image payload averaging 0.4 bpnzac.
  - Splits kept each cover with its stego versions. The ranking metric favoured the low false-alarm region (wAUC).
  - Winners fine-tuned ImageNet-pretrained networks.
- Phone-specific points:
  - iPhone captures HEIF by default; JPEG requires Settings → Camera → Formats → Most Compatible [Apple]. Use original camera JPEGs, never converted or re-saved ones.
  - StegoAppDB holds over 810,000 cover and stego images from at least 10 phone models and 24 devices, with provenance; it was built for mobile stego apps [StegoAppDB] (abstract only).
  - At quality 99–100, or custom tables "close" to them, the RJCA detects any embedding, including small payloads [BF-RJCA] abstract and §I. Measure the quantization tables of the target phones.
  - For a fixed bpnzac, the security of LSB-flipping schemes such as Jsteg moves in the opposite direction to J-UNIWARD as quality rises, with a turn near 100 [BF-QF] abstract. MnemoCode's |q| LSB replacement belongs to the first family in kind; how far that carries over is unverified.
- File-level forensics: quantization tables, Huffman codes, thumbnails and EXIF together form a camera signature that is highly distinctive across 1.3 million images from 773 cameras and phones [KJF11] (abstract only). Any change the program makes to file structure (Huffman re-optimisation, marker order, EXIF, MPF secondary images, thumbnail) is a detector by itself and needs its own test.

## 7. Metrics and confidence intervals

- Report at the level of the whole photo; window-level numbers are diagnostics only.
  - P_E = ½ min(P_FA + P_MD) (the classic metric) [PK15] §1.1.
  - FA50 (FP-50): the false-alarm rate at 50 % detection, the dependable-steganalysis benchmark [PK15] §1.1. Also MD5: missed detections at 5 % false alarm [YBFG19] eq. 1–3.
  - Per-photo AUC, plus wAUC = (2·A_0.4 + A_1)/3 as in ALASKA#2 [YBKF20] eq. 1.
  - The ROC on a log false-alarm axis.
- P_E and AUC say little about the low false-alarm regime that matters in practice [PK15] §1. Use three disjoint sets: train, validation (thresholds, hyperparameters) and test (a single final number) [PK15] §1.1. Split by device and by capture session, never by window. Pevný & Ker split by actor; ALASKA#2 kept each cover with its stegos [YBKF20].
- Confidence intervals:
  - Bootstrap over photos, resampling cover–stego pairs together and clustering by device unit. Windows from one photo are not independent.
  - For AUC: the DeLong method [DeLong], with the clustered-ROC extension when several photos share a device or scene [Obuchowski] (records only; standard methods).
  - For a false-alarm rate at a fixed threshold: an exact binomial interval [CP34]. Zero alarms in n covers bounds the rate at 3/n with 95 % confidence [HLH83].
  - To measure a false-alarm rate p robustly, Pevný & Ker suggest about 5/p cover examples (5×10⁶ for 10⁻⁶) [PK15] §5. A fitted model allows claims below 1/S only by extrapolation [Ker06] §4 fn. 5.
- Paired design: the same covers are used for every density and record size, so compare configurations with paired tests (DeLong is built for correlated ROC curves [DeLong]).

## 8. Initial study design

### 8.1 Cover selection
- Use full-resolution camera JPEGs. Record the capture setting and exclude exports from messaging, cloud or editing tools from the native JPEG cohort.
- Keep all metadata, the thumbnail and MPF as written by the camera.
- Sample across device models and, where possible, physical units. Include representative JPEG capture modes, ISO settings and scenes.
- Log per photo: model, unit, mode, size, quantization tables (flag tables near QF 99–100), and N_e, the count of luminance AC coefficients with |q| ≥ 2.
- Splits: disjoint train / validation / test by unit and capture session (no bursts across splits).
- Threat models:
  - W1, same-model warden: train and test on the same models, different units.
  - W2, held-out-device warden: at least one model never seen in training.
  - W3, oracle-location warden: upper bound only.

### 8.2 Stego made by the real program
- Embed with the released binary, recording its version and hash. Use fresh random passwords per photo and the real record format.
- Grid: record sizes spanning the realistic range (for example 256 B, 1 KB, 4 KB, and the largest the product allows) × every density (64, 32, 16, 8, 4, 2). One stego per cover per configuration for the paired tests. For a "realistic mixed" training set, give each cover a random configuration drawn from the usage prior [SF15] §6.2.
- Log per stego: c (changes, from the coefficient diff), f = d·m/N_e, root rate c/√N_e, and the change map (for R-oracle and diagnostics).
- Make the candidate replacements (±1 ternary STC with J-UNIWARD [JUNI], J-MiPOD [JMiPOD] and J-CRFW costs) at the same record sizes on the same covers.
- File-structure check before any statistics: compare markers, tables, Huffman codes, EXIF, MPF, thumbnail and file-size distribution between cover and stego [KJF11]. Any systematic difference is a finding by itself.

### 8.3 Training windows, per algorithm
- Window: 512×512 px (64×64 blocks), aligned to the 8×8 grid and cut in the DCT domain so that no recompression happens. Keep colour channels, because chroma serves as a reference [YBFG19] §2.5.
- 12 MP (4032×3024) gives 35 full windows; 48 MP (8064×6048) gives 165 (arithmetic).
- Train separate detectors on:
  - (a) top-K R-oracle windows,
  - (b) top-K R-SCA windows, with β̂ computed per section 4.3, using Monte-Carlo re-embedding for MnemoCode,
  - (c) R-uniform windows (baseline).
  - Use K of about 4–8 per photo so that each photo does not dominate.
- Paired windows (same location), pair constraint in minibatches, curriculum from the largest record and lowest density down to the smallest and highest ([TF18]; [YBFG19]). Use an ImageNet-pretrained backbone without early stride [YBKF20], or SRNet. Add an SCA variant that takes β̂ as an input channel [Chaumont] §1.5.2.
- Train one detector on the mixed configuration prior and specialised ones per density.
- If quantization tables are near QF 99–100, add an RJCA detector [BF-RJCA].
- MnemoCode replaces LSBs, so also run targeted LSB-replacement statistics (pairs of values, WS with change probabilities) as cheap extra detectors (summarised in [SF15] §1).

### 8.4 Test on whole photos
- Score every aligned window (R-uniform), or the top-K by R-SCA computed from the test photo itself, never R-oracle.
- Poolers, all fitted on validation photos only:
  - mean;
  - max and top-k mean;
  - a correlator / matched filter, weighting each window by its expected shift estimated by re-embedding into the test photo [CSF17], [YDF22];
  - a learned pooler on moments or the score set ([TF18], [YBFG19], [TEP]).
- Calibrate on validation covers to remove per-source bias [Ker06] §4.2. Report per device group and for the held-out device.

### 8.5 Sample sizes the sources suggest
- Training, for scale reference:
  - About 10,000 images of 256² (5,000 pairs) for a mid-size CNN to reach rich-model accuracy without CSM; reaching the irreducible-error region probably needs more than a million images [Chaumont] §1.3.
  - Error keeps falling as a power law with more data: on a diverse 256² JPEG set (QF 75, J-UNIWARD 0.2 bpnzac), [Ruiz21] measured P_E 37.7 % with 20k training images (covers plus stegos) and predicted 30.9 % at 2M.
  - Earlier datasets: BOSS+BOWS2 gave 14,000 pairs [Chaumont] §1.3. ALASKA#2 had 75,000 covers with 3 stego versions each [YBKF20].
  - Simple online learners need a few hundred thousand examples [LK12] §5.
  - Windows multiply the examples, but the independent unit is the photo.
  - The initial proposal called for a 2,000-photo pilot across two models and at least 10,000 photos across five or more models for the main run. It proposed ImageNet initialisation.
- Testing:
  - With 1,000 cover and 1,000 stego photos per configuration, P_E has a 95 % half-width of about ±2 points near P_E = 0.4 (binomial arithmetic). A false-alarm rate near 1 % is measured to within roughly a factor of 2.
  - To claim FA ≤ 0.1 %, at least 3,000 covers with zero alarms [HLH83], or about 5,000 covers to measure it [PK15].
  - At least 1,000 test cover photos per device group, including the held-out model.

### 8.6 What to report
For each algorithm × density × record size × warden (W1, W2, W3) × window rule × pooler: per-photo P_E, FA50, MD5, AUC and wAUC with bootstrap CIs, plotted against the root rate c/√N_e; per-model and per-quality breakdowns; the file-structure check; and the window-level ROC as a diagnostic.

## 9. Evidence gaps

- No published measurement of CNN steganalysis on whole 12–48 MP photos was found. Phone-scale behaviour of moment pooling and tile pooling is untested.
- No paper was found that trains on windows cut at actual change locations of whole-image stego (R-oracle). The closest are tSRM and SCA detectors and Tsang's smart crops, which match local variance, not change density.
- The density/SRL table and the keyed-candidate analysis were derived under a uniform-cost, independent-element model.
- Not read beyond abstract or record: ALASKA organiser papers [ALASKA1], [GCBB20], [DBF16], [JMiPOD], [KJF11], [StegoAppDB], [ATS], [Tang14], [DeLong], [Obuchowski].
- Phone JPEG qualities and quantization tables were not verified from primary sources; measure them.

## Sources

[Ker06]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK18D.pdf "Ker, Batch steganography and pooled steganalysis, IH 2006"
[Ker08]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK32B.pdf "Ker, Pevný, Kodovský, Fridrich, The square root law of steganographic capacity, MM&Sec 2008"
[Ker13]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK57B.pdf "Ker et al., Moving steganography and steganalysis from the laboratory into the real world, IH&MMSec 2013"
[KP12]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK53B.pdf "Ker, Pevný, Batch steganography in the real world, MM&Sec 2012"
[LK12]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK50B.pdf "Lubenko, Ker, Going from small to large data in steganalysis, SPIE 2012"
[PK15]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK65B.pdf "Pevný, Ker, Towards dependable steganalysis, SPIE 2015"
[Ker17]: https://www.cs.ox.ac.uk/andrew.ker/docs/ADK71B.pdf "Ker, The square root law of steganography: bringing theory closer to practice, IH&MMSec 2017"
[TF18]: http://ws2.binghamton.edu/fridrich/Research/Scale-1.12.16.pdf "Tsang, Fridrich, Steganalyzing images of arbitrary size with CNNs, EI 2018"
[YBFG19]: http://ws2.binghamton.edu/fridrich/Research/ALASKA-preprint1.pdf "Yousfi, Butora, Fridrich, Giboulot, Breaking ALASKA, IH&MMSec 2019"
[YBKF20]: http://ws2.binghamton.edu/fridrich/Research/Alaska-2-Revised.pdf "Yousfi, Butora, Khvedchenya, Fridrich, ImageNet pre-trained CNNs for JPEG steganalysis, WIFS 2020"
[SF15]: http://ws2.binghamton.edu/fridrich/Research/mismatched-payload-Final.pdf "Sedighi, Fridrich, Effect of imprecise knowledge of the selection channel on steganalysis, IH&MMSec 2015"
[DSHCF14]: http://ws2.binghamton.edu/fridrich/Research/maxSRM-final.pdf "Denemark et al., Selection-channel-aware rich model, WIFS 2014"
[DBF16]: http://ws2.binghamton.edu/fridrich/Research/SCA_JPEG_final1.pdf "Denemark, Boroumand, Fridrich, Steganalysis features for content-adaptive JPEG steganography, IEEE TIFS 2016, doi:10.1109/TIFS.2016.2555281"
[MiPOD]: http://ws2.binghamton.edu/fridrich/Research/MiPOD.pdf "Sedighi, Cogranne, Fridrich, Content-adaptive steganography by minimizing statistical detectability, IEEE TIFS 2016"
[JMiPOD]: https://doi.org/10.1145/3369412.3395075 "Cogranne, Giboulot, Bas, Steganography by minimizing statistical detectability: the cases of JPEG and color images, IH&MMSec 2020"
[JUNI]: https://doi.org/10.1186/1687-417X-2014-1 "Holub, Fridrich, Denemark, Universal distortion function for steganography in an arbitrary domain, EURASIP JIS 2014"
[CSF17]: http://ws2.binghamton.edu/fridrich/Research/practical-strategies.pdf "Cogranne, Sedighi, Fridrich, Practical strategies for content-adaptive batch steganography and pooled steganalysis, ICASSP 2017"
[YDF22]: http://ws2.binghamton.edu/fridrich/Research/BS-revision-jf.pdf "Yousfi, Dworetzky, Fridrich, Detector-informed batch steganography and pooled steganalysis, IH&MMSec 2022"
[TEP]: http://ws2.binghamton.edu/fridrich/Research/transformer_v8.pdf "Kaziakhmedov, Fridrich, Transformers for pooled steganalysis"
[BAG]: http://ws2.binghamton.edu/fridrich/Research/BSPS_bag_gain_TIFS.pdf "Dworetzky, Fridrich, Explaining the bag gain in batch steganography, IEEE TIFS"
[Chaumont]: https://arxiv.org/abs/1904.01444 "Chaumont, Deep learning in steganography and steganalysis from 2015 to 2018"
[Ruiz21]: https://arxiv.org/abs/2012.14816 "Ruiz et al., Analysis of the scalability of a deep-learning network for steganography into the wild"
[Zhu]: https://arxiv.org/abs/1807.11428 "Zhang, Zhu, Liu, Liu, Efficient feature learning and multi-size image steganalysis based on CNN"
[KSF14]: http://ws2.binghamton.edu/fridrich/Research/SPIE2014_CSM_final.pdf "Kodovský, Sedighi, Fridrich, Study of cover source mismatch in steganalysis, SPIE 2014"
[GCBB20]: https://doi.org/10.1016/j.image.2020.115888 "Giboulot, Cogranne, Borghys, Bas, Effects and solutions of cover-source mismatch in image steganalysis, SP:IC 2020"
[ALASKA]: https://alaska.utt.fr "ALASKA challenge site"
[ALASKA1]: https://dl.acm.org/doi/10.1145/3335203.3335726 "Cogranne, Giboulot, Bas, The ALASKA steganalysis challenge, IH&MMSec 2019"
[Kaggle]: https://www.kaggle.com/c/alaska2-image-steganalysis "ALASKA2 on Kaggle"
[BF-RJCA]: http://ws2.binghamton.edu/fridrich/Research/rounding-mystery-09.pdf "Butora, Fridrich, Reverse JPEG compatibility attack, IEEE TIFS"
[BF-QF]: http://ws2.binghamton.edu/fridrich/Research/steganalysis-JPEG-source-11.pdf "Butora, Fridrich, Effect of JPEG quality on steganographic security, IH&MMSec 2019"
[ATS]: https://arxiv.org/abs/1703.00796 "Lerch-Hostalot, Megías, Unsupervised steganalysis based on artificial training sets"
[Tang14]: https://dblp.org/rec/conf/ih/TangLLH14.html "Tang, Li, Luo, Huang, Adaptive steganalysis against WOW embedding algorithm, IH&MMSec 2014"
[KJF11]: https://farid.berkeley.edu/downloads/publications/tifs11a.pdf "Kee, Johnson, Farid, Digital image authentication from JPEG headers, IEEE TIFS 2011"
[StegoAppDB]: https://arxiv.org/abs/1904.09360 "Newman et al., StegoAppDB, EI 2019"
[Apple]: https://support.apple.com/en-us/116944 "Apple, Using HEIF or HEVC media on Apple devices"
[DeLong]: https://doi.org/10.2307/2531595 "DeLong, DeLong, Clarke-Pearson, Biometrics 1988"
[Obuchowski]: https://doi.org/10.2307/2533958 "Obuchowski, Nonparametric analysis of clustered ROC curve data, Biometrics 1997"
[CP34]: https://doi.org/10.1093/biomet/26.4.404 "Clopper, Pearson, Biometrika 1934"
[HLH83]: https://doi.org/10.1001/jama.1983.03330370053031 "Hanley, Lippman-Hand, If nothing goes wrong, is everything all right? JAMA 1983"

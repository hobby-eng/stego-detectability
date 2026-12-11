# External detectors for JPEG steganalysis

Research note, 2026-11-10. Question: what could a real analyst run in 2026 on whole JPEG photos, and how would each tool apply to MnemoCode's output: LSB replacement of |q| on luma AC coefficients with |q| >= 2, at password-keyed candidate positions, with J-UNIWARD costs and a binary STC (h = 10). The analyst knows the algorithm (Kerckhoffs). Sources are linked inline. "Unverified" means I could not confirm the claim from a primary source. Nothing was downloaded or run except reading web pages and repository files, plus one header read of four local photos (section 0).

## Findings

1. **Validate pretrained detectors on the study cohort.** Aletheia, the ALASKA2 winners and the ALASKA1 models were all trained on ±1 or F5-type embedding, at 0.05 to 0.5 bpnzac, on 512×512 images with the standard libjpeg quality factors (QF 75/90/95). MnemoCode makes LSB replacement changes at about 10⁻³ of eligible coefficients (estimate below), in 12 MP phone photos with custom quantization tables. Transfer to the historical MnemoCode profile requires direct measurement. Evaluate published checkpoints and detectors trained on matched covers and embeddings.
2. **Targeted statistics can test LSB replacement.** Structural and histogram attacks on LSB replacement in DCT coefficients (chi-square, category attack, Kodovský–Fridrich ZMH, WS for JPEG) work on a single image without training, although their sensitivity still depends on the cover population and embedding method. The |q| >= 2 rule and the keyed positions do not block them, because an analyst who knows the rule simply rebuilds the pairs on |q|. Their published noise floor is about 10⁻³ to 10⁻² change rate, which is above what a 1 KiB record makes but close to what 8 KiB at balanced or higher density makes. ±1 embedding removes this whole class of attacks ([Dworetzky et al.](https://par.nsf.gov/servlets/purl/10301792), Introduction: the WS-type approach "is fundamentally limited to LSB replacement").
3. **Selection-channel awareness is most useful at small payloads.** Selection-channel-aware detectors, which train and test where the algorithm would actually embed, gain most at small payloads ([Denemark et al. 2016](https://doi.org/10.1109/TIFS.2016.2555281); [SRNet paper, Table V](http://ws2.binghamton.edu/fridrich/Research/SRNet.pdf); [Song et al. 2015](https://koreascience.kr/article/JAKO201506464512669.do)). No ready-made tool picks crops from whole photos by expected change mass, so that part has to be built.
4. **QF 99 and 100 require separate evaluation.** The reverse JPEG compatibility method detected several DCT-domain embedding schemes, including at small payloads, under the reported encoder conditions ([Butora & Fridrich, TIFS 2020](https://doi.org/10.1109/TIFS.2019.2940904)), and an implementation ships in sealwatch. One of four local sample photos (Galaxy S3 Mini, VISION) has an all-ones luma table.

## 0. JPEG sample measurements

| Sample photo (one per device, not representative) | Size | Luma quant table min..max | Nearest standard libjpeg QF |
|---|---|---|---|
| iPhone 14, CSAFE `IMG_0894.JPG` | 4032×3024 | 2..12 | custom table (closest QF 95, poor fit) |
| Galaxy S21, CSAFE `20230623_162749.jpg` | 4000×3000 | 3..19 | custom table (poor fit) |
| Redmi Note 8T, FloreView `D04_L2S5C3.jpg` | 4000×3000 | 1..5 | exactly QF 98 |
| Galaxy S3 Mini, VISION `D01_I_nat_0153.jpg` | 2560×1920 | 1..1 | **QF 100** |

These values come from Pillow's `quantization` on the files listed in `measure.txt`.

**Estimated change count.** MnemoCode's capacity printout for the iPhone 14 sample (archived as `out/p1-analyze.log` in the local JPEG records) roughly doubles at each density step: 2,310 B at minimum up to 65,777 B at maximum. With 64 down to 2 candidates per bit, that implies about 1.1–1.2 M eligible luma coefficients, about 10% of the photo's 12 M luma AC coefficients. The lower bound on changes for binary syndrome coding at relative payload α = 1/density is H⁻¹(α) changes per candidate; STC approaches this bound ([Filler et al. 2011](https://doi.org/10.1109/TIFS.2011.2134094)). That gives:

| Record | Density | Changes (lower bound) | Change rate of eligible |
|---|---|---|---|
| 1 KiB | minimum (64/bit) | ~750 | ~7×10⁻⁴ |
| 1 KiB | maximum (2/bit) | ~1,800 | ~1.6×10⁻³ |
| 8 KiB | balanced (16/bit) | ~7,700 | ~7×10⁻³ |
| 8 KiB | maximum (2/bit) | ~14,400 | ~1.3×10⁻² |

Real counts are higher, because J-UNIWARD-weighted STC minimizes cost rather than the number of changes. Measure them from the saved output files and matched covers. The output files differ from the originals by only 1–5 bytes, which suggests the original headers are kept. Header preservation was not verified.

## 1. Overview

| Tool / method | Detects | Input for whole photos | Maturity, offline use | License | Relevance to the legacy JPEG profile |
|---|---|---|---|---|---|
| **Aletheia** | Outguess, Steghide, nsF5, F5, J-UNIWARD, J-MiPOD (EfficientNet-B0); F5 calibration; pixel-domain LSB structural attacks | 512×512 RGB; `effnetb0-predict` averages tiles, `auto` reads only the top-left 512×512 | Active (last commit 2026-11-03); offline possible after pre-fetching external code | MIT (external Octave code has its own licenses) | Low out of the box (embedding, QF and payload mismatch). Useful as a training pipeline |
| **ALASKA2 2nd place (ABBA McCandless)** | J-UNIWARD, J-MiPOD, UERD at QF 75/90/95 | Expects the ALASKA2 512×512 folder layout | 2020 code; weights 1.1 + 2.0 GB as a GitHub release | MIT (repo) | Low out of the box. Strong backbones to fine-tune |
| **ALASKA2 1st place (G. Xu)** | same | — | Write-up on Kaggle; no public code or weights found | unverified | — |
| **ALASKA1 models (DDE)** | J-UNIWARD, UED, EBS, nsF5, QF 95 only | Arbitrary-size aggregation | Unmaintained, TF1 era | Research/non-profit | Low (QF 95 standard table, other embedders) |
| **sealwatch** (Innsbruck) | chi2/SPA/WS (spatial), F5 attack, RJCA (JPEG), DCTR/GFR/JRM/PHARM + FLD ensemble, CNNs | Features are size-agnostic histograms; Rust backends for DCTR/GFR | Active (PyPI 2026.6, uploaded 2026-11-01); pip wheels | MPL-2.0 | High as a toolkit: whole-photo features plus RJCA. No detector trained for MnemoCode |
| **DDE Lab Matlab/TF code** | SCA-DCTR, SCA-GFR, SCA-PHARM, DCTR, GFR, SRNet, PhaseAwareNet, JIN-SRNet | Matlab feature extraction on any size | Reference code, page dated 2018 | Research/non-profit | High for selection-channel-aware analysis once adapted to MnemoCode's selection channel |
| **stegdetect** | jsteg, outguess 0.13b, jphide, invisible secrets, F5, appended data | Whole file | Abandoned (2002, mirror 2018), 32-bit build | BSD-style with advertising clause | None: sequential chi-square, wrong sign pairing |
| **StegExpose** | LSB in pixels of PNG/BMP | Lossless only | Abandoned (2018) | none stated | Not applicable to JPEG coefficients |
| **Targeted JPEG-LSB attacks** (chi-square, category/GCA, ZP, Yu, JWS, ZMH, LRT) | Jsteg-like LSB replacement in DCT coefficients | Whole image, no training | Papers; no maintained code found | — | **The main specific risk** for the current module, scaling with record size |
| **RJCA / incompatible blocks** | Any DCT-domain embedding at QF 99/100 | Whole image | Published 2020/2024; in sealwatch | MPL-2.0 (sealwatch) | Relevant to near-lossless tables; effectiveness depends on encoder and input conditions |
| **Commercial (e.g. StegoHunt)** | Signatures, YARA rules and hashes of 1,000+ known tools, plus "anomalies" | Whole file | Closed | Proprietary | Unknown; an open-source tool can be given a signature through any file artifact |

## 2. Details

### Aletheia ([repo](https://github.com/daniellerch/aletheia), [JOSS](https://doi.org/10.21105/joss.05982))

- **JPEG commands** ([INSTALL.md](https://github.com/daniellerch/aletheia/blob/master/INSTALL.md), [ml.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/options/ml.py), [tools.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/options/tools.py)):
  - `auto`, `dci` and `dci-si`: DCI-SI checks for Outguess, Steghide, nsF5 and J-UNIWARD ([auto.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/options/auto.py)).
  - `effnetb0-predict` and `effnetb0-dci-predict`.
  - `calibration`: the F5 attack.
  - `gfr` and `dctr` feature extraction, used with `e4s` / `e4s-predict`.
  - `srnet` training.
  - `brute-force-*` for Steghide, F5, OutGuess and others.
  - `print-dct-diffs` and `plot-dct-histogram`.
  - The structural attacks `spa`, `rs`, `ws`, `triples` and `aump` read pixel planes, so they are spatial-domain only ([structural.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/options/structural.py)).
- **Pretrained JPEG models** ([models README](https://github.com/daniellerch/aletheia/blob/master/aletheia-models/README.md)):
  - Files: `effnetb0-{A,B}-alaska2-{steghide,outguess,nsf5,f5,jmipod,juniw,juniw+wiener}.h5`, trained on ALASKA2 covers.
  - Test scores: J-UNIWARD 0.759, J-MiPOD 0.837.
  - The README's "secure payloads" table gives J-UNIWARD 0.537 at 0.05 bpnzac and 0.603 at 0.10.
  - Under cover-source mismatch the J-UNIWARD model falls to 0.561 on imagenet-mini.
  - The per-model training payload is not stated. The training tutorial embeds random payloads of 0.05–0.50 ([training doc](https://github.com/daniellerch/daniellerch.github.io/blob/master/stego/aletheia/v03/training-en.md)), so this is unverified for the published files.
  - The QFs are inherited from ALASKA2 (75/90/95); this is inferred from the training corpus. Aletheia does not identify them per checkpoint.
- **Large photos** ([models.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/models.py)):
  - The network takes 512×512×3 decoded RGB in uint8, divided by 255.
  - `predict`, used by `effnetb0-predict`, cuts the image into non-overlapping 512 tiles (the last tile aligned to the edge) and **averages** the tile scores. A few changed tiles are therefore diluted across about 48 tiles of a 12 MP photo.
  - `dci_si_method`, used by `auto`, takes **only the top-left 512×512**. The code comment says so: "with big images we are only analyzing a small part".
  - Grayscale images are skipped.
  - Training discards any image that is not 512×512 (train generator), which is consistent with ALASKA2 images being 512×512. I could not read the Kaggle data page.
- **Offline install:**
  - `pip3 install git+https://github.com/daniellerch/aletheia`, plus Octave packages, imagemagick, steghide and outguess (INSTALL.md).
  - Python 3.11 with `tensorflow==2.15.0.post1` ([requirements.txt](https://github.com/daniellerch/aletheia/blob/master/requirements.txt), [prepare_env.sh](https://github.com/daniellerch/aletheia/blob/master/prepare_env.sh)).
  - The models are plain git files of about 49 MB each, with no LFS.
  - Octave code (`J_UNIWARD_COLOR`, `NSF5_COLOR`, the jpeg_toolbox) is fetched on first use from `aletheia-external-resources`, with a license prompt, and cached ([utils.py](https://github.com/daniellerch/aletheia/blob/master/aletheialib/utils.py)). `download-external` pre-fetches it all.
  - The documented prefetch command could support offline use. The procedure was not tested.
- **License:** MIT ([LICENSE.txt](https://github.com/daniellerch/aletheia/blob/master/LICENSE.txt)).
- **Transfer limitations.** A published checkpoint needs new calibration and transfer testing on this study's camera covers. Four differences affect transfer:
  - It was trained for ±1 simulators, not LSB replacement.
  - Its lowest payload, 0.05 bpnzac, is already about 0.54.
  - Tile averaging or a top-left crop dilutes the changes.
  - Phone quantization tables differ from the training data.

  Its real use for an adversary is the training pipeline (`effnetb0`, `srnet`, `e4s` on GFR/DCTR) applied to MnemoCode-generated stego images.

### ALASKA2 (Kaggle 2020) solutions

- **Dataset:** 3 × 25,000 covers at QF 75, 90 and 95; J-UNIWARD, J-MiPOD and UERD; an average of 0.4 bpnzac, scaled per image to equalize difficulty ([Cogranne et al., WIFS 2020](https://hal.science/hal-02950094/document); [Yousfi et al. 2021](https://par.nsf.gov/servlets/purl/10301784)). Top teams found that one network for all three QFs worked as well as one network per QF (Cogranne et al.). The organizers caution that with only three QFs this may not generalize to other quantization tables.
- **1st place, Guanshuo Xu:**
  - Write-up at [Kaggle discussion 168548](https://www.kaggle.com/c/alaska2-image-steganalysis/discussion/168548), as cited by Yousfi et al. 2021.
  - Mostly SE-ResNet18 with stride and pooling removed from the first layers (Cogranne et al.).
  - I found no public code or weights (unverified).
- **2nd place, ABBA McCandless** ([repo](https://github.com/BloodAxe/Kaggle-2020-Alaska2), [documentation PDF](https://github.com/BloodAxe/Kaggle-2020-Alaska2/blob/master/documentation/ABBA_McCandless_documentation.pdf): "Private Leaderboard Place: 2"):
  - The repository is MIT ([LICENSE](https://github.com/BloodAxe/Kaggle-2020-Alaska2/blob/master/LICENSE)).
  - Weights are published as [release 1.0.0](https://github.com/BloodAxe/Kaggle-2020-Alaska2/releases): `abba_models.zip` (1.11 GB) and `eugene_models.zip` (2.02 GB). `abba/download_weights.py` also points to `dde.binghamton.edu`. No separate license for the weights was found.
  - The ensemble contains EfficientNet B2–B7, MixNet, SRNet per QF, and DCTR/JRM per QF 75/90/95, stacked with CatBoost/XGBoost.
  - It takes non-rounded decompressed RGB/YCbCr as input. Training took about 4 weeks on 3×Titan RTX.
  - The documentation records that "some form of Selection Channel Awareness didn't work" for SRNet, and that predicting the embedding mask "didn't improve CV".
- **Other code:** the 25th-place [lRomul/argus-alaska](https://github.com/lRomul/argus-alaska) is MIT; I did not check it for weights.
- **Relevance:** The inputs are fixed to 512×512 at QF 75/90/95 and the embedders are ±1 schemes at 0.4 bpnzac on average. Transfer to 12 MP photographs with camera-specific tables and smaller payloads was untested in this survey. These architectures provide reference backbones: ImageNet-pretrained EfficientNet with the "surgical" stride changes ([Yousfi et al. 2021](https://par.nsf.gov/servlets/purl/10301784)), fine-tuned on MnemoCode output.

### ALASKA1 models ([YassineYousfi/alaska](https://github.com/YassineYousfi/alaska))

- Color-separated SRNet feature extractors and "arbitrary size steganalysis using pretrained detectors".
- The README states: "shared models are only for JPEG quality factor 95".
- Weights come from `dde.binghamton.edu`. The repository is marked unmaintained.
- License: research and non-profit only ([LICENSE.md](https://github.com/YassineYousfi/alaska/blob/master/LICENSE.md)).
- The arbitrary-size method follows [Fuji-Tsang & Fridrich 2018](https://doi.org/10.2352/issn.2470-1173.2018.07.mwsf-121).
- Relevance: this is the only ready-made whole-image aggregation I found, but it fits only QF 95 standard tables and ALASKA1 embedders.

### sealwatch ([repo](https://github.com/uibk-uncover/sealwatch), [PyPI](https://pypi.org/project/sealwatch/))

- **License and install:** MPL-2.0, version 2026.6, `pip install sealwatch` (wheels include the Rust backend).
- **JPEG tools:**
  - The F5 histogram attack and **RJCA**.
  - JRM, cc-JRM, DCTR, PHARM and GFR features with the FLD ensemble, matching the DDE reference implementations (README).
  - chi2, SPA and WS are spatial-domain.
  - No SCA feature sets are listed.
- **"Pretrained" networks** (from the source):
  - B0/B4 load ImageNet weights, to be fine-tuned ([_efficientnet.py](https://github.com/uibk-uncover/sealwatch/blob/main/sealwatch/nn/efficientnet/_efficientnet.py)).
  - SRNet loads JIN-SRNet from [DDELab/deepsteganalysis](https://github.com/DDELab/deepsteganalysis/releases) ([_srnet.py](https://github.com/uibk-uncover/sealwatch/blob/main/sealwatch/nn/srnet/_srnet.py)).
  - UcNet loads J-UNIWARD weights trained on "a small ImageNet" ([UCNet repo](https://github.com/revere7/UCNet_Steganalysis), no license file).
  - XuNet is trained against spatial LSBM.
- **Relevance:** This is the most practical modern toolkit. An analyst can extract DCTR or GFR on whole photos and train an ensemble on their own MnemoCode stego images. RJCA covers QF 100 photos. No model fits MnemoCode as shipped.

### DDE Lab reference code ([feature extractors page](http://dde.binghamton.edu/download/feature_extractors/))

- **Available:** `SCA_JPEG.zip` (SCA-DCTR, SCA-GFR, SCA-PHARM; [Denemark, Boroumand, Fridrich, TIFS 2016](https://doi.org/10.1109/TIFS.2016.2555281)), DCTR, GFR, PHARM, CC-JRM, SRNet (TensorFlow), PhaseAwareNet, and JIN-SRNet (PyTorch). License: free for research and non-profit use.
- **How SCA is done in JPEG:** per-coefficient change rates β are mapped to an upper bound on pixel-domain L1 distortion per 8×8 block and fed alongside the image ([SRNet paper, Sec. V, eq. 2](http://ws2.binghamton.edu/fridrich/Research/SRNet.pdf)). Computing the selection channel from the stego image instead of the cover costs little, because costs are "typically insensitive to embedding changes" (same section).
- **Gains:** SCA-SRNet against SRNet for J-UNIWARD lowers P_E from 0.3201 to 0.2690 at QF 75 / 0.1 bpnzac, and from 0.4277 to 0.3712 at QF 95 / 0.1 bpnzac (Table V).
- I did not verify whether `SRNet.zip` contains the SCA branch.
- **To use against MnemoCode:** β must be MnemoCode's own selection channel: zero outside luma AC |q| >= 2, and the STC change probability from J-UNIWARD costs elsewhere. A ±1-magnitude flip fits the same L1 bound.

### stegdetect ([mirror](https://github.com/abeluck/stegdetect), [man page](https://github.com/abeluck/stegdetect/blob/master/stegdetect.1))

- Covers jsteg, outguess 0.13b, jphide, invisible secrets, F5 (`-tf` header check, `-tF` slow test) and appended data.
- The mirror says: "UNMAINTAINED. USE AT OWN RISK". It builds under `linux32`.
- License: BSD-style with an advertising clause ([LICENSE](https://github.com/abeluck/stegdetect/blob/master/LICENSE)).
- **The jsteg test** ([stegdetect.c](https://github.com/abeluck/stegdetect/blob/master/stegdetect.c), `histogram_chi_jsteg`):
  - It runs a chi-square test on signed value pairs (2k, 2k+1), over growing prefixes of the coefficient stream. That design targets sequential embedding.
  - For negative values the pairs are (−2,−1), (−4,−3), whereas MnemoCode flips (−2,−3), (−4,−5).
- **Background:** [Provos & Honeyman](http://www.citi.umich.edu/u/provos/papers/detecting.pdf) scanned 3 million images and found no hidden message.
- **Relevance:** none. Keyed, scattered embedding defeats the sequential chi-square ([Westfeld 2008](https://www2.htw-dresden.de/~westfeld/publikationen/westfeld-ih08.pdf): it "fails if the message is pseudo-randomly straddled").

### StegExpose ([repo](https://github.com/b3dk7/StegExpose))

- The README describes it as built "for detecting LSB … steganography in lossless images such as PNG and BMP", using SPA, RS, chi-square and primary sets.
- Java; GitHub shows no license; last push 2018.
- It does not apply to DCT-coefficient embedding.

### Targeted attacks on LSB replacement of JPEG coefficients

- **Mechanism:** LSB replacement on random coefficients moves each pair's frequencies toward each other: f′(2x) = f(2x) − (ℓ/2)(f(2x) − f(2x+1)) ([Lee, Westfeld, Lee, IH 2007, eq. 3–4](https://www2.htw-dresden.de/~westfeld/publikationen/lee.westfeld.lee.ih07.pdf)). MnemoCode's flip |q| 2↔3, 4↔5, … is exactly this pair equalization on |q|. Westfeld's preprocessing already deletes unused values and re-maps the rest ([IH 2008, Sec. 4.1](https://www2.htw-dresden.de/~westfeld/publikationen/westfeld-ih08.pdf)), so removing |q| <= 1 and using |q| is a one-line change for a Kerckhoffs analyst.
- **Methods:**
  - [Westfeld & Pfitzmann chi-square (1999)](https://doi.org/10.1007/10719724_5): sequential.
  - [Westfeld, "Detecting Low Embedding Rates" (2002)](https://doi.org/10.1007/3-540-36415-3_21): not read here.
  - Zhang–Ping and Yu et al. histogram estimators.
  - [Category attack (2006)](https://doi.org/10.1007/11922841_4) and its generalised version (GCA, 2007).
  - [Böhme, WS for JPEG covers (2008)](https://doi.org/10.1007/978-3-540-88961-8_13).
  - Westfeld's 72 spatial attacks adapted to DCT (JRS, JWS, JSPA, JPairs).
  - [Kodovský & Fridrich, ZMH quantitative attacks (TIFS 2010)](http://dde.binghamton.edu/kodovsky/pdf/Kod10-tifs.pdf).
  - [Thai, Cogranne, Retraint, LRT on a DCT model (ICIP 2013)](https://doi.org/10.1109/ICIP.2013.6738912): not read here.
- **Published sensitivity:**
  - GCA on Jsteg reaches ρ = 0.366 at 0.01 bpc (AUC ≈ 0.68) and ρ = 0.911 at 0.04 bpc, with FPR at 50% TPR of 0.24 and 0.010, on 900 heterogeneous CBIR images (Lee et al. 2007, Table 1).
  - ZMH estimators have median absolute errors on the 10⁻³–10⁻² change-rate scale, on 1.5–6 MP and 512-side images (Kodovský & Fridrich, Fig. 3, axes ×10⁻²). Larger images give better estimates, "as expected due to the square-root law" ([Ker et al. 2008](https://doi.org/10.1145/1411328.1411349)).
  - Jsteg at 0.01 bpc changes about 0.5% of usable coefficients.
- **Application to the historical MnemoCode profile.**
  - A 1 KiB record (about 7×10⁻⁴ to 1.6×10⁻³ of eligible coefficients) sits below the published floors.
  - 8 KiB at balanced density or higher (about 7×10⁻³ to 1.3×10⁻²) reaches the range where these attacks begin to work.
  - Luma-only embedding and cost-adaptive concentration help the analyst, who can restrict the histogram to luma and to low-cost coefficients.
  - These attacks need no training, so phone-specific cover models matter less.
- **Software.** The survey found no maintained implementation of JPEG GCA, ZMH or JWS. stegdetect has only the sequential chi-square, and the sealwatch and Aletheia structural attacks are spatial. The methods are short enough for an analyst to implement from the papers.

### RJCA and incompatible blocks (QF 99/100)

- [RJCA (Butora & Fridrich, TIFS 2020)](https://doi.org/10.1109/TIFS.2019.2940904) "reliably detects any type of steganography as well as small payloads" and "is limited to quality factors 99 and 100".
- [Levecque, Butora, Bas (TIFS 2024)](https://arxiv.org/abs/2402.13660) detect incompatible blocks at QF 100. Their method beats e-SRNet for payloads 0.001–0.01, and they state it "does not generate false positives".
- Code: `sealwatch.rjca`.
- Locally, the Galaxy S3 Mini sample is QF 100 and the Redmi sample is QF 98, which is outside the stated range. Recommendation: MnemoCode should refuse or warn on carriers with all-ones or near-ones luma tables.

### Commercial and forensic

- The StegoHunt MP [datasheet](https://www.wetstonetech.com/pdf/StegoHunt_MP_Datasheet.pdf) describes YARA rules and hash sets for 1,000+ data-hiding applications, plus artifacts and "structural and statistical anomalies". It is closed source, so its methods are unverified.
- JPEG header forensics can tell camera-original files from re-saved ones ([Kee, Johnson, Farid 2011](https://doi.org/10.1109/TIFS.2011.2128309)). That is a separate check, not done here.

## 3. Training and testing where each algorithm would embed

- **Evidence for:**
  - [Song et al. 2015](https://koreascience.kr/article/JAKO201506464512669.do) rank DCT coefficients by the embedder's own distortion and extract features only from the lowest-cost subset. For J-UNIWARD at 0.1 bpac, accuracy rose from 52.88% to 67.11% (CC-JRM-S). Small subsets suit low payloads and can hurt at high payloads.
  - SCA-GFR and SCA-SRNet gain most at small payloads ([Denemark et al.](https://doi.org/10.1109/TIFS.2016.2555281); [SRNet Table V](http://ws2.binghamton.edu/fridrich/Research/SRNet.pdf)).
- **Evidence of limits:** in ALASKA2 (0.4 bpnzac on average, payload spread across channels), the 2nd-place team saw no gain from SCA in SRNet or from mask prediction ([ABBA documentation](https://github.com/BloodAxe/Kaggle-2020-Alaska2/blob/master/documentation/ABBA_McCandless_documentation.pdf)).
- **Whole photos:** no tool picks crops by expected change. Aletheia averages tiles or uses the top-left crop; the ALASKA1 models aggregate over the whole image. The planned pipeline uses the following steps:
  - Compute the cost map of the scheme under test on each photo: J-UNIWARD for J-UNIWARD output, J-MiPOD for J-MiPOD output, J-CRFW for J-CRFW output. For the current LSB module, use J-UNIWARD costs restricted to luma AC |q| >= 2.
  - Convert the costs to change probabilities at the actual payload.
  - Rank 512×512 tiles, aligned to the 8×8 grid, by summed change probability.
  - Train and test on the top-k tiles separately for each scheme, optionally adding the β map as an SCA input.

  The full-grid and selection-guided scores support a comparison of window selection. The latter is valid only when window selection uses the image available to the detector.
- **Selection probabilities averaged over keys.** The following is a model-based interpretation. Without the password, the analyst cannot know which candidates were drawn. The per-coefficient change probability averaged over keys is still the candidate fraction times the cost-driven STC probability. The spatial pattern the analyst targets therefore survives, only scaled down.

## 4. What this means for the measurement plan

- Run Aletheia `effnetb0-predict` and `auto` on MnemoCode outputs only as the "casual analyst" baseline, and report them as such.
- The adversaries to measure are:
  - **(a)** a quantitative LSB-pair attack on luma |q| >= 2 (ZMH or GCA re-implemented), on whole photos, with no training;
  - **(b)** a detector trained on MnemoCode's own output from the same phone models, on cost-ranked tiles, with and without SCA;
  - **(c)** RJCA on any QF ≥ 99 carrier.
- Replace the change-count estimates in section 0 with measured counts, from coefficient differences between the archived output JPEGs and their covers.

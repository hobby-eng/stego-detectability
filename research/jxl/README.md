# JPEG XL format and steganalysis research

Development notes for an independent JPEG XL study. The observations and literature search below are dated December 8, 2026. The evaluation plan concerns native VarDCT and treats other JPEG XL profiles as separate populations.

## Contents

- [Format and coding modes](#format-and-coding-modes)
- [Hypotheses](#hypotheses)
- [Preliminary observations](#preliminary-observations)
- [Evaluation plan](#evaluation-plan)
- [Cover sources and encoders](#cover-sources-and-encoders)
- [Literature review](#literature-review)
- [References](#references)

## Format and coding modes

JPEG XL can store a bare codestream or a container with metadata and, where present, data for reconstructing a JPEG. Record the file's coding mode and origin before comparing detectors.

| Profile | What it represents |
| --- | --- |
| VarDCT | Transform coefficients from regions of different sizes and shapes. The primary subject of this study is native lossy VarDCT. |
| Modular | Pixel-domain coding used for lossless images. It needs its own detector representation and evaluation. |
| JPEG reconstruction | An existing JPEG's 8×8 coefficients are preserved. With the reconstruction data, the original JPEG can be recovered byte for byte. JPEG detectors can be evaluated on the recovered JPEG. |
| JPEG XL in DNG | A JPEG XL codestream carried inside a RAW container. Record the container, coding mode and capture or export path. |

[Format and implementation overview](https://github.com/libjxl/libjxl/blob/main/doc/xl_overview.md)

### Transform selection in libjxl

The standard allows 27 transform types. Ten fit within an 8×8 region:
DCT 8×8, DCT 4×4, DCT 2×2, DCT 4×8 and 8×4, IDENTITY, and four AFV
variants. Larger square DCTs are 16×16, 32×32, 64×64, 128×128 and
256×256. Rectangular sizes are 16×8, 32×8, 32×16, 64×32, 128×64 and
256×128 in both orientations. The largest transform is 256×256.

The libjxl 0.13.0 encoder heuristics leave out 128- and 256-pixel transforms
and 32×8 or 8×32. The largest selected transform is 64×64. The following
details come from the source and effort guide:

- **Effort 1–4** uses 8×8 DCT throughout with uniform quantization. The
  combination of XYB and ANS still distinguishes it from JPEG.
- **Effort 5** adds DCT 4×4, DCT 2×2 and IDENTITY within 8×8 regions,
  and aligned merges up to 64×64. Adaptive quantization and Gaborish are active.
- **Effort 6 and above** adds DCT 4×8, 8×4, AFV, and searches for unaligned
  16×8, 16×16, and 32×32 transforms.
- **Effort 8–9** adds Butteraugli passes for the quantization map. Effort
  10 uses a more thorough adaptive quantization search and disables
  chunked encoding.
- **Distance** affects selection. Below 5, the heuristic increasingly
  favours DCT 2×2 and IDENTITY as distance falls. Above 4, it penalizes
  4×4, 4×8, and AFV. Small distances favour 8×8 over large blocks.
- **`--faster_decoding`** of 2 or more removes 64×32 and 64×64.
  At 4, it also removes 32×32.
- **Chunked encoding** depends on size (threshold 2048×2048), effort
  and distance. Image size can therefore affect the observed statistics.

[Transform-selection source](https://github.com/libjxl/libjxl/blob/v0.13.0/lib/jxl/enc_ac_strategy.cc) · [Effort guide](https://github.com/libjxl/libjxl/blob/main/doc/encode_effort.md)

Cho, Kwon and Choi observed that transform selection in the version they
studied depended strongly on compression and could assign smaller blocks
to homogeneous textures. They proposed a different partition strategy.
Block-size distributions can therefore vary by encoder version.
[IEEE Access, 2021](https://doi.org/10.1109/access.2021.3102235)

## Hypotheses

### Coefficient pairs and joint costs

A pair of coefficients can encode a bit through the parity of their sum.
Changing either coefficient by ±1 flips that parity, so the encoder can use
the less expensive change.

Equal coefficient values alone do not encode a bit. The decoder needs a defined
function of the pair. Parity is the simplest such function. It is a syndrome
code with parity-check matrix `[1 1]`, one bit per two positions, and at most
one change per pair. Pair parity resembles the smallest STC construction.
The study will measure whether a larger STC improves coding efficiency at the same payload.

The research question is whether pair selection and joint costs affect detectability at matched payload. A native JPEG XL pair can span adjacent transforms of different sizes.

- Use the same covers and recoverable payload for all variants. Match the coding budget when comparing cost models.
- Use J-UNIWARD as the JPEG cost baseline and a fixed VarDCT baseline for native JPEG XL.
- Report refusals, change counts and detectability separately.
- Change one component per ablation:
  1. Standard STC over the full set of eligible positions.
  2. The pair-position mask with additive costs.
  3. Joint costs following BBC or DeJoin.
  4. A control with partners randomly reassigned within comparable contexts.

Keep the other conditions fixed to distinguish the effects of the mask,
frequency, cost and code. Compare the bits actually recovered and report
refusals separately. Pair parity is the syndrome `[1 1]`. Exact equivalence
to a given STC construction depends on the parity-check matrix and trellis
labelling.

### Transform-aware VarDCT costs

The JPEG XL encoder chooses a transform size and type at each location
through its AC strategy map. It also controls quantization strength. The
hypothesis is that an embedding cost should take the existing libjxl map,
transform shape and size, and local quantization step into account.

A change in a 64×64 transform can affect 4,096 pixels, compared with 64 pixels
in an 8×8 transform. For an orthonormal DCT, an equal normalized coefficient
step preserves L2 energy. The relevant quantity is the decoded response,
including its location in smooth or textured regions, the reconstruction
levels, colour from luma (CfL), and decoder filters. The proposed cost should
use that response, as J-UNIWARD uses pixel-domain impact for JPEG.

The JPEG XL decoder can apply Gaborish and EPF filtering. Computing the response with the study's decoder settings matches the representation available to the detector.

- Fix the encoder, settings, transform map and payload.
- Encode a clean control through the same path without a payload.
- Study changes to the transform map in a separate ablation.

## Preliminary observations

These exploratory measurements describe the inputs and detectors used in the pilot.

- In the iPhone files examined, the encoder used 8×8 blocks exclusively.
  Block-size-dependent costs offer no variation in those files. A different
  transform size would introduce a feature absent from the sample. On Adobe
  files, recompression with libjxl selected the same block type at 92–98% of
  positions. The partition-encoding experiment has been deferred.
- **E1, eight images.** Accounting for decoder smoothing moved about 23% of
  changes, chiefly through the texture estimate. In E2, both settings gave
  detector error rates of 0.46–0.50. The comparison on 120 crops did not
  establish a difference in detectability.
- **E3, 120 crops, payloads 0.3 and 0.6.** The detector scored the submitted file
  alone. A conventional UNIWARD-style cost performed best among the tested
  variants. Decoder filtering provided no reliable gain. The naive
  side-informed variant and the rule excluding zero coefficients were
  detectably different. E4 would test a cost that accounts for encoder
  behaviour.
- **Transition around zero.** In the iPhone samples, the 0↔±1 transition
  occurred at a dead-zone boundary of 0.56–0.62, compared with 0.5 under
  standard rounding. A VarDCT analogue of SI-UNIWARD would need to account
  for that boundary.

## Evaluation plan

### Initial measurements

1. Identify cameras, phones and software that produce JPEG XL. Track standalone files and codestreams embedded in RAW containers. Documented examples are listed in the [source survey](#native-jpeg-xl-sources).
2. Find sample files, confirm their licences, and record the source and size
   of each download.
3. Record the coding mode (VarDCT or Modular, lossy or lossless), transform
   types and sizes, quantization field, decoder filters, effort and distance
   where available, and encoder traces. Compare the device output with libjxl
   output across settings.
4. Report what the devices write, compare it with libjxl output and relate the differences to the [open questions](#open-questions).

### Cohorts, controls and records

For each run, record the original file identity, input provenance, encoder and decoder versions, settings, coding mode, transform map, quantization and filter flags. Assign files derived from the same source image to the same data partition.

Compare the original file, a clean output produced by the same writer path, and the corresponding output with a synthetic payload. Reopen the written files with an independent reader and verify structure and bit-exact recovery before scoring. Record refusals and unscored cases alongside successful pairs. Report detection at a fixed false-alarm rate with paired uncertainty estimates and label the encoder conditions associated with each result.

### Corpus construction

The ALASKA work and Giboulot et al. show why a shift in RAW processing can
reduce transfer between cover sources. Build that variation into the corpus:

1. Develop the RAWs with different settings and tools. Candidates are
   darktable and RawTherapee through their CLIs, rawpy or LibRaw, and
   Adobe Camera Raw where available. Vary demosaicing, denoising, sharpening,
   resizing and cropping, as in ALASKA.
2. Encode with representative settings. The proposed grid includes libjxl
   0.11, 0.12, and 0.13, efforts 5–9 with emphasis on 7, and distances
   0.5–3 (approximately qualities 68–96 under the libjxl 0.13.0 mapping).
   Include distinct encoders such as libjxl-tiny, jxl-encoder, and the
   older libjxl used by Squoosh.
3. Record each file's parameters and assign train and test by processing
   pipeline. Keep a separate cohort for JPEG reconstruction because its
   8×8 coefficients come from the input JPEG.
4. Use device captures for cohorts intended to represent in-camera JPEG XL. Keep these captures identifiable by device and coding mode, including JPEG XL in DNG. The software-generated cohorts represent the encoders used to create them.

### Encoder fingerprints

The search found no controlled study that predicts JPEG XL encoder identity
or configuration. Related JPEG evidence comes from the header signatures
in Kee et al. and the decoded-pixel codec classifier in Häfner et al.
Ölmez et al. tested one version and effort and identify transfer to
other settings as an open question.

The format and available parsers suggest several measurable characteristics:

- Container versus bare codestream, and the presence and ordering of
  EXIF, XMP, JUMBF, and the `jbrd` JPEG reconstruction box.
- Frame flags for XYB, Gaborish, EPF passes, synthetic noise, patches,
  splines, dots, custom quantization tables, and group order.
- Transform frequencies. At effort 4 or below libjxl uses 8×8 DCT,
  as does the inspected hydrium path. libjxl-tiny uses 8×8, 8×16 and
  16×8. The inspected libjxl path selects no block larger than 64×64.
- Quantization map and coefficient statistics that may depend on
  encoder heuristics and version.

A controlled experiment should compare outputs with a matched cover
encoder and settings, for example libjxl 0.13, effort 7 and distance 1.
A same-path control can help separate embedding traces from encoder traces.
The size of those differences remains unmeasured in this review.

### Open questions

1. **Adaptive VarDCT costs.** The search found no WARP-like study accounting
   for variable transform sizes, XYB, adaptive quantization, Gaborish and EPF.
2. **VarDCT steganalysis.** The search found no variable-block counterparts
   to DCTR/GFR, trained detectors, or open cover–stego datasets. The
   [double-compression study](#double-compression) addresses a related but distinct task.
3. **Encoder decisions.** HEVC studies examined partition choices
   and their detection. The search found no JPEG XL embedding study using
   transform type, quantization maps, chroma from luma, or EPF strength.
4. **Side-informed embedding.** The search found JPEG work using rounding
   errors from an uncompressed source, with no corresponding VarDCT study.
5. **Encoder fingerprints.** It remains to measure how JPEG XL encoder
   versions and effort settings affect observable traces.
6. **Lossless Modular coding.** The search found no JPEG XL studies of
   embedding through Modular predictors or the context tree.
7. **Reversible embedding and watermarking.** JPEG XL appeared as a
   compression attack in watermark studies. The search found no native method.
8. **Mixed and same-quality recompression.** JPEG→lossy JPEG XL, JPEG XL→JPEG,
   and same-quality double compression remain open in the [double-compression study](#double-compression).
9. **Native JPEG XL covers.** The search found no open collection of
   native photos with recorded encoder settings.

## Cover sources and encoders

### Native JPEG XL sources

The search did not identify a camera or phone that captures ordinary
photos directly to standalone `.jxl` files. In the devices found here,
JPEG XL is used inside DNG 1.7 RAW containers. Standalone files generally
came from software export or lossless JPEG reconstruction workflows.

#### Documented sources

| Source | Date | Output and evidence |
| --- | --- | --- |
| Apple iPhone 16 Pro and 16 Pro Max | September 2024, iOS 18 | ProRAW DNG offers JPEG Lossless (Most Compatible), JPEG-XL Lossless, and JPEG-XL Lossy. Ordinary HEIF/JPEG capture is separate. Lossless uses Modular. The lossy VarDCT mode was not independently confirmed in this review. Apple lists `AVVideoCodecType.JPEGXL` from iOS 18 and macOS 15 in its documentation metadata. Its ProRAW support page does not identify JPEG XL. [MacRumors](https://www.macrumors.com/how-to/iphone-16-pro-choose-jpeg-xl-proraw-formats/) · [Codec type](https://developer.apple.com/documentation/avfoundation/avvideocodectype/jpegxl) · [ProRAW](https://support.apple.com/en-us/119916) |
| Third-party iPhone applications | iOS 18 | A developer reports using `AVVideoQualityKey` at 1.0 for lossless ProRAW and lower values for lossy. Editing capture metadata can fall back to JPEG compression. The report recommends checking support per device and mentions iPhone 17 Pro. [Developer report](https://juniperphoton.substack.com/p/supporting-jpeg-xl-compression-in) |
| Samsung Galaxy S24, Expert RAW | January 2024 | DNG 1.7 with JPEG XL. Samsung's documentation does not identify the coding mode. Users report that Lightroom displays lossy and that 12 MP files occupy 5–6 MB. This does not confirm the mode. No primary source was found for later models. [Cloudinary](https://cloudinary.com/blog/samsung-now-supports-dng-1-7-including-jpeg-xl) · [Samsung CamCyclopedia](https://community.samsung.com/in/conversations/CamCyclopedia/JPEG-XL-Image-Codec/r2_15356525) |
| Adobe DNG 1.7 | June 2023 | Compression code 52546 supports lossy and lossless JPEG XL in linear, demosaiced RAW data. The rawspeed and ExifTool discussions distinguish it from raw CFA mosaics. Adobe's specification page returned 403. [rawspeed issue](https://github.com/darktable-org/rawspeed/issues/516) · [ExifTool forum](https://exiftool.org/forum/index.php?msg=82342) · [Adobe specification](https://helpx.adobe.com/camera-raw/desktop/dng-and-file-formats/digital-negative.html) |
| Adobe DNG Converter, Camera Raw 16 and Lightroom | From 2023 | The rawspeed discussion reports lossy JPEG XL from DNG Converter, and JPEG XL in DNGs from PTGui panoramas and Adobe denoising. [rawspeed issue](https://github.com/darktable-org/rawspeed/issues/516) |
| VueScan 9.8.51 Professional | February 2026 | Writes standalone `.jxl` for processed and raw scans. The announcement does not specify a quality setting. [Hamrick announcement](https://www.hamrick.com/blog/vuescan-jpeg-xl-png-output-formats.html) |

In a DNG, the JPEG XL stream represents linear sensor data after
demosaicing. The image is usually tiled, with a separate stream per tile.
This defines a distinct population from standalone JPEG XL photographs.

#### Unconfirmed cases

- Firmware and announcements checked through December 2026 did not
  establish JPEG XL or JPEG XL-in-DNG capture for Canon, Sony, Nikon,
  Fujifilm, Leica, Hasselblad, DJI, or Google Pixel.
- CAST and Shikino High-Tech announced the JPEG-XL-E camera encoder
  IP block in November 2025, with VarDCT support. No camera using it
  was identified, and the transform sizes were not disclosed.
  [Announcement](https://semiwiki.com/forum/threads/cast-introduces-jpeg-xl-encoder-ip-core-for-high-quality-on-camera-still-image-compression.24026/) · [Altera listing](https://www.altera.com/asap/offering/po-3331/jpeg-xl-e-jpeg-xl-encoder)
- An unsourced report claims partial JPEG XL support in the Exynos 2400
  image signal processor. This was not confirmed.
- Camac advertises Bayer RAW with JPEG XL compression. Standalone
  JPEG XL versus DNG output was not checked. [App Store](https://apps.apple.com/us/app/id6670243455)
- An Open Camera fork uses a library to recompress the captured photo.
  The request to add JPEG XL to upstream Open Camera was open.
  [Fork](https://github.com/nicolas-raoul/OpenCamera-JPEG-XL) · [Upstream request](https://sourceforge.net/p/opencamera/tickets/1019)

### Lossy JPEG XL encoders

Most applications in the survey use libjxl and expose different subsets
of its parameters. **Distance** controls distortion (0 for lossless,
1.0 nominally visually lossless, and larger values for stronger compression).
**Quality** is a JPEG-like scale mapped to distance. **Effort** controls
the encoder search and influences transform selection. **Decoding speed**
(`faster_decoding`) changes transform selection and trades fidelity
for faster decoding.

In libjxl 0.13.0, quality 100 maps to distance 0. For `30 ≤ q < 100`, the SDK maps quality to `distance = 0.1 + (100 − q) × 0.09`, so quality 90 gives distance 1.0 and quality 95 gives 0.55. Record the JPEG quality estimate and JPEG XL distance independently when comparing a JPEG input with a JPEG XL re-encode. The upstream release list
records libjxl 0.11.0 in September 2024, 0.12.0 on July 1, 2026,
and 0.13.0 on November 11, 2026, with fixes for 0.7–0.11 released
in February 2026. [Encoder source](https://github.com/libjxl/libjxl/blob/v0.13.0/lib/jxl/encode.cc) · [Release list](https://github.com/libjxl/libjxl/releases)

| Application | Encoder and lossy support | Controls and evidence |
| --- | --- | --- |
| cjxl | libjxl; yes | `-d` distance, `-q` quality, `-e` effort 1–10 (11 lossless with the expert flag), `--faster_decoding` 0–4, `--gaborish`, `--epf` −1 to 3, `--noise`, `--photon_noise_iso`, `--resampling`, `--dots`, `--patches`, `-p` / `--progressive_ac`, `--disable_perceptual_optimizations`, and `-j` (`--lossless_jpeg`). JPEG input defaults to lossless reconstruction mode. Source reviewed. [CLI](https://github.com/libjxl/libjxl/blob/v0.13.0/tools/cjxl_main.cc) · [Effort](https://github.com/libjxl/libjxl/blob/main/doc/encode_effort.md) |
| Adobe Lightroom Classic 13+ / Camera Raw 16+ | Undisclosed; yes | JPEG XL export including HDR. Users report quality 1–13 with 13 lossless. Adobe acknowledged lossy ProPhoto RGB colour artifacts. Help information was checked through search results; other help pages returned 403. [HDR export](https://helpx.adobe.com/lightroom-classic/desktop/process-and-develop-photos/hdr-output.html) · [Forum](https://community.adobe.com/t5/lightroom-classic-bugs/color-artifacts-in-jpeg-xl-prophoto-rgb/idi-p/14678954) |
| Adobe Photoshop 26.8+, June 2025 | Undisclosed; yes | **File → Save a Copy** offers Lossy with quality up to 100, or Lossless. Help page returned 403. [Release notes](https://helpx.adobe.com/photoshop/using/whats-new/2025-6.html) · [Forum](https://community.adobe.com/questions-712/help-with-save-as-jpeg-xl-settings-1181082) |
| darktable 4.2+ | libjxl; yes | Quality 4–100 (100 lossless), effort 1–9 (default 7), tier 0–4 for decoding speed, original colour space or XYB, bit depth, and integer or floating-point samples. Documentation reviewed. [CLI guide](https://docs.darktable.org/usermanual/development/en/special-topics/program-invocation/darktable-cli/) · [Lua API](https://docs.darktable.org/lua/stable/lua.api.manual/types/dt_imageio_module_format_data_jpegxl/) |
| RawTherapee 5.11 | Import only | JPEG XL reading. The forum discussion did not identify an export request. [Release](https://rawtherapee.com/downloads/5.11) · [Forum](https://discuss.pixls.us/t/rawtherapee-jpeg-xl-import/43189) |
| GIMP 3.x | libjxl; yes | Lossless, Compression/maxError (distance), Effort/Speed (default Squirrel, effort 7), 8- or 16-bit, and CMYK export. Documentation reviewed. [Export guide](https://docs.gimp.org/3.2/en/file-jpegxl-export.html) |
| Krita 5.x | Library not named in source; yes | Quality, effort (Lightning to Tortoise), decoder speed, forced Modular, resampling, photon noise, dots and patches, EPF, Gaborish, group order including center first, group size, and progressive coding. Documentation reviewed. [JPEG XL guide](https://docs.krita.org/en/general_concepts/file_formats/file_jxl.html) |
| Affinity | Undisclosed; lossy reported | Users report a lossy quality control. One did not find a lossless option. Documentation unverified. [Software list](https://jpegxl.info/resources/software-support.html) · [User report](https://forums.macrumors.com/threads/exporting-problem-affinity-jxl.2482599/) |
| XnView MP | libjxl; yes | Quality and Compression, which users describe as effort. Dialogs have separate settings. [Forum](https://newsgroup.xnview.com/viewtopic.php?p=201166) · [Product page](https://www.xnview.com/en/jpeg-xl-viewer/) |
| IrfanView | Read/write libjxl plugin; yes | Plugin 4.76.2 updated to libjxl 0.13.0. The checked plugin listing does not identify the available settings. [Plugins](https://www.irfanview.com/plugins.htm) |
| ImageMagick | libjxl; yes | `-quality` maps to distance. Additional settings are `-define jxl:distance`, `jxl:quality`, `jxl:effort`, and `jxl:decoding-speed`. Source reviewed. [Coder](https://github.com/ImageMagick/ImageMagick/blob/main/coders/jxl.c) |
| libvips 8.11+ (`jxlsave`) | libjxl; yes | `distance` (default 1.0), `Q`, `effort`, `tier`, `lossless`, and `bitdepth`. Documentation reviewed. [API](https://www.libvips.org/API/current/method.Image.jxlsave.html) |
| FFmpeg (`libjxl`) | libjxl; yes | `effort` 1–9 (default 7), `distance` (default 1.0), `modular`, and `xyb`. `-q` maps to distance. Source reviewed. [Encoder](https://github.com/FFmpeg/FFmpeg/blob/master/libavcodec/libjxlenc.c) |
| Squoosh | libjxl; yes | Pins commit `9f54464` from January 18, 2022, before 0.7. The older interface and encoder provide a distinct source for comparison. Source reviewed. [Makefile](https://github.com/GoogleChromeLabs/squoosh/blob/dev/codecs/jxl/Makefile) |
| Iridient Developer 5 for macOS | Undisclosed; reported | The software list reports lossless, near-lossless, and lossy support. Unverified. [Software list](https://jpegxl.info/resources/software-support.html) |
| Apple iOS and macOS | Proprietary; ProRAW supports lossy | `UTType.jpegxl` is listed from iOS 18.2 and macOS 15.2 in the documentation metadata. A developer reports using `CGImageDestination`; Apple does not explicitly document JPEG XL encoding through ImageIO on that page. [Type](https://developer.apple.com/documentation/uniformtypeidentifiers/uttype-swift.struct/jpegxl) · [Developer report](https://juniperphoton.substack.com/p/supporting-jpeg-xl-compression-in) |
| jxl-encoder (imazen, Rust) | Independent libjxl-based Rust implementation; VarDCT and Modular | The README compares it with libjxl 0.12.0. Available under AGPL or a commercial licence. The reported crates.io version was 0.3.4, October 2026. [GitHub](https://github.com/imazen/jxl-encoder) · [docs.rs](https://docs.rs/crate/jxl-encoder/latest) |
| libjxl-tiny | Simplified reference for hardware encoders; yes | Uses aligned 8×8, 8×16, and 16×8 transforms. Source reviewed. [GitHub](https://github.com/libjxl/libjxl-tiny) · [Coding tools](https://github.com/libjxl/libjxl-tiny/blob/main/doc/coding_tools.md) |
| jixel (Rust) | Port of libjxl-tiny; yes | Quality. [GitHub](https://github.com/awxkee/jixel) |
| hydrium (C) | Independent streaming VarDCT encoder | Partial source review found 8×8 blocks and fixed parameters. The project describes itself as early-stage. [GitHub](https://github.com/Traneptora/hydrium) |
| JPEG-XL-E (CAST / Shikino) | Proprietary VarDCT IP | Settings undisclosed. See [unconfirmed cases](#unconfirmed-cases). |

jxl-oxide and jxl-rs, the Chrome decoder, are decoders. jpegxl-rs is a
Rust wrapper around libjxl. [jxl-oxide](https://github.com/tirr-c/jxl-oxide) · [jxl-rs](https://github.com/libjxl/jxl-rs)

### Public RAW datasets

| Dataset | Contents | Reported terms and evidence |
| --- | --- | --- |
| RAISE | 8,156 NEF files, three Nikon cameras, 2011–2014, about 350 GB. | Noncommercial research and education, with citation. [Site](http://loki.disi.unitn.it/RAISE/) · [Terms](https://loki.disi.unitn.it/RAISE/download.html) · [MMSys 2015 paper](https://doi.org/10.1145/2713168.2713194) |
| MIT-Adobe FiveK | 5,000 DNGs from Canon and Nikon cameras, with five expert edits per photo. | Two Adobe licences covering different file lists. Use is limited to the licensee's own research. [Site](https://data.csail.mit.edu/graphics/fivek/) · [Licence](https://data.csail.mit.edu/graphics/fivek/legal/LicenseAdobe.txt) |
| ALASKA2 RAW | 80,000 RAW images from over 40 camera models, from phones to full-frame, with processing scripts using RawTherapee 5.7, NumPy and Pillow. | CC BY-NC-ND 4.0. The review treats locally derived JXL files as research inputs and does not propose distributing them. [Site](https://alaska.utt.fr/) · [RAW and scripts](https://alaska.utt.fr/ALASKA_v2_RAWs_scripts.zip) |
| raw.pixls.us | One or more RAW samples per model across a wide variety of cameras. | Mostly CC0. Check the licence on each file. [Site](https://raw.pixls.us/) |
| iRAW (IEEE DataPort, 2026) | 3,203 uncompressed DNGs from iPhone 16 Pro Max, 17 Pro and 17 Pro Max, covering 20 sensors and four lenses. | CC BY 4.0. Registration requirements for download were not checked. [Dataset](https://ieee-dataport.org/documents/iraw-multi-lens-uncompressed-iphone-camera-dataset-ai-driven-multimedia-forensics) |

The DDE BOSSbase download contains processed grayscale images without RAW
sources. [DDE downloads](https://dde.binghamton.edu/download/)

## Literature review

### Findings

The sources searched yielded no publication or GitHub implementation of
steganography or steganalysis specific to native VarDCT. A November 2026
study detects double compression in VarDCT. A 2024 study distinguished
JPEG XL from nine other codecs using decoded pixels. [Search limitations](#search-limitations) describes
the databases and recent publications the search could have missed.

The search identified seven related items, excluding the general ANS
background reference: two papers focused on JPEG XL itself (double
compression and perceptual encryption), four studies that include JPEG XL
as a condition, and one CTF challenge. None of the seven evaluates native
VarDCT steganography or steganalysis.

### JPEG XL studies

#### Double compression

Ölmez E., Ateş M. U., Akbulut O. *Detecting Double Compression in JPEG XL
Images via Frequency-Aligned Band Histograms.* Electronics 15(22), 5430,
November 20, 2026. Full text reviewed. [Article](https://www.mdpi.com/2079-9292/15/22/5430) · [DOI](https://doi.org/10.3390/electronics15225430)

The study uses VarDCT with libjxl 0.13.0, effort 7, and distances 0.5–5.
It distinguishes single compression from JPEG XL recompression at a
different quality. The authors extract quantized luminance coefficients
without full decoding and align variable-size DCT blocks to 27 frequency
bands based on an 8×8 block. They exclude DCT2×2, IDENTITY, and AFV from
that alignment. A CNN with about 1.8 million parameters classifies band
histograms from 385,114 JPEG AI crops at 512×512.

Accuracy was 82.06% per crop and 89.32% per image. It was 97.81% when the
first compression was stronger and 66.50% when the first was weaker.
The study uses one encoder version and effort and leaves JPEG-to-JXL
chains untested. The authors reported no prior JPEG XL double-compression
detector. The coefficient extraction and frequency alignment are relevant
to VarDCT steganalysis.

#### Codec recognition from decoded pixels

Häfner M., Radovic A., Langer M., Findenig S., Uhl A. *Forensic Recognition
of Codec-Specific Image Compression Artefacts.* ACM IH&MMSec 2024,
pp. 131–136. Abstract reviewed through Semantic Scholar after ACM returned
403. [DOI](https://doi.org/10.1145/3658664.3659648) · [Abstract API](https://api.semanticscholar.org/graph/v1/paper/DOI:10.1145/3658664.3659648?fields=title,abstract)

The study uses lossy JPEG XL. The abstract omits its encoder settings.
A ResNet-18 classifies ten codecs from decoded pixels, including JPEG,
JPEG 2000, JPEG XR, JPEG XL, AVIF, HEIC, BPG, and WebP. Accuracy was
nearly perfect under strong compression and a little above 85% at high
quality across all ten classes. This indicates that codec conversion can
leave detectable pixel-domain traces.

#### Pixel LSB under lossy compression

Pădure T. *Spatial Least Significant Bit Steganography Under Lossy Compression:
Fragility and a Robust Transform-domain Alternative.* Romanian Cyber Security
Journal 8(2), pp. 3–17, autumn 2026. Full text reviewed. [DOI](https://doi.org/10.54851/v8i2y202601) · [Article](https://rocys.ici.ro/current-issue/spatial-least-significant-bit-steganography-under-lossy-compression-fragility-and-a-robust-transform-domain-alternative/)

The study applies spatial LSB embedding before JPEG, WebP, or JPEG XL
compression. For JPEG XL it used libjxl 0.12.0 through imagecodecs,
with distances 1.0 and 3.0. Bit-error rates were 49.98% and 50.02%.
The alternative combining QIM and Reed–Solomon was tested only on JPEG.
The comparison shows that spatial LSB did not survive the tested
lossy JPEG XL settings. Native embedding in the JPEG XL bitstream was
outside its scope.

#### Perceptual encryption by scrambling coefficient signs

Okawa S., Watanabe O. *Perceptual Encryption Method for JPEG XL Compressed
Images based on Sign-Scrambling of DCT Coefficients.* IEEE GCCE 2025,
pp. 219–222. Abstract reviewed. [DOI](https://doi.org/10.1109/gcce65946.2025.11275434) · [OpenAlex](https://api.openalex.org/works/doi:10.1109/gcce65946.2025.11275434)

The encoder scrambles VarDCT coefficient signs to make the image visibly
unintelligible without a key. The authors report little impact on compression
efficiency. This gives a precedent for altering VarDCT coefficients during
encoding. Its objective is perceptual encryption. The second author also
co-authored a 2025 JPEG XL review.

#### JPEG XL as a test condition

- Löwenstein K., Uhl A. *Compression Robustness of Copy-Move Detection
  Digital Image Forensic Techniques.* IWBF 2025. Abstract reviewed.
  Four copy-move detectors were tested against eight lossy codecs.
  The abstract names four ISO/IEC JPEG standards collectively.
  The [double-compression study](#double-compression) identifies JPEG XL among them. The study reported
  a decrease at strong compression for classical detectors that did
  not occur for the trained detectors. [DOI](https://doi.org/10.1109/IWBF63717.2025.11113453)
- Bhowmik D. et al. *Assessing Media Authenticity Through Watermarking in
  the Context of the JPEG Trust Standard.* IEEE ICIP 2026. Abstract
  reviewed. The study tested four watermarking methods against several
  attacks, including JPEG XL compression. The abstract gives no separate
  JPEG XL results. The related 2026 benchmark lists JPEG XL without
  encoder settings. [DOI](https://doi.org/10.1109/icip61757.2026.11630453) · [Benchmark](https://jpeg-trust-community.github.io/watermarking/benchmark/index.html)
- Hsieh P. A., Wu J.-L. *A Review of the Asymmetric Numeral System and Its
  Applications to Digital Images.* Entropy 24(3), 375, 2022. The review
  discusses ANS entropy coding, also used by JPEG XL, and its applications
  to copyright and integrity. It does not study JPEG XL bitstreams or
  JPEG XL steganography. [Article](https://www.mdpi.com/1099-4300/24/3/375)

#### Software and demonstrations

- The BSidesSF 2026 `image-progress` CTF challenge reportedly uses order
  permutations of 256×256 groups in the JPEG XL frame table of contents.
  Decoding a truncated file exposes the group order. It leaves the fully
  decoded image unchanged. The challenge itself was not tested. A nonstandard
  order could be detected by parsing the table of contents and comparing
  it with the usual or center-first order. [Challenge description](https://github.com/ljagiello/ctf-skills/blob/main/ctf-forensics/stego-advanced-2.md)
- GitHub code search for `steganography jxl` returned no results while
  a control query succeeded. CryptPix accepts JPEG XL as input, embeds
  in pixels, and outputs PNG. Chaya lists JPEG XL as a possible future
  lossless container. Jxl-TripleStack combines JPEG XL, PDF, and WebAssembly
  in a single container. [CryptPix](https://dev.to/asahina-aoi/cryptpix-steganography-aes-256-gcm-hmac-sha-256-argon2id-synch-hill-stc-viterbi-10l7) · [Chaya](https://github.com/xerohackcom/Chaya) · [Jxl-TripleStack](https://github.com/FrankSx/Jxl-TripleStack)
- The ResearchGate result for JPEG XL steganography was the [pixel LSB study](#pixel-lsb-under-lossy-compression).

### Related work in other formats

Variable transforms, Gaborish and EPF decoder filters, and encoder-chosen
partitions distinguish native VarDCT from JPEG. The following works address
related properties.

| Format | Study | Method and relevance |
| --- | --- | --- |
| HEVC (used in HEIC) | Zhao H. et al. *A Video Steganography Method Based on Transform Block Decision for H.265/HEVC.* IEEE Access, 2021. Abstract reviewed. [DOI](https://doi.org/10.1109/access.2021.3059654) · [PDF](https://ieeexplore.ieee.org/ielx7/6287639/9312710/09354802.pdf) | Encodes multiple bits through one change to a transform partition flag. A precedent for investigating VarDCT AC strategy choices. |
| HEVC | Zhang X. et al. *H.265/HEVC Video Steganalysis Based on CU Block Structure Gradients and IPM Mapping.* 2026. Abstract reviewed. [arXiv 2602.11547](https://arxiv.org/abs/2602.11547) | Uses a partition change map as network input to detect changes in block structure. |
| HEIF | Furushita Y., Fontani M., Bianchi S., Piva A., Ramponi G. *A Lightweight Double Compression Detector for HEIF Images Based on Encoding Information.* Sensors 24(16), 5103, 2024. Abstract reviewed. [Article](https://www.mdpi.com/1424-8220/24/16/5103) | Identifies double compression using encoding information. JPEG XL frame headers and block maps offer related evidence. |
| AV1 (used in AVIF) | Catania L. et al. *Introducing AV1 Codec-Level Video Steganography.* ICIAP 2022, LNCS. Search result only. [DOI](https://doi.org/10.1007/978-3-031-06427-2_24) · [Repository](https://www.iris.unict.it/handle/20.500.11769/546160) | Reports up to 1,024 characters in 40 seconds of video. The search found no adaptive method for AVIF still images. |
| AVIF, HEIF, WebP, JPEG | Almalchy M. T. et al. *Codec-conditioned Image Hiding under a Matched Training Budget: Evidence from JPEG, WebP, HEIF and AVIF Recompression.* IJIES, 2026. Abstract reviewed. [DOI](https://doi.org/10.22266/ijies2026.1231.47) | Trains recompression-resistant image-in-image models. Reported detector accuracy exceeded 0.98 for all models. |
| WebP | Li B. et al. *Texture-Adaptive Cost Modeling via Residual Frequency Quantization and Predictive Order Awareness for WebP Steganography* (WARP). IEEE TCSVT, 2026. Abstract reviewed. [DOI](https://doi.org/10.1109/tcsvt.2026.3666535) | Models decoded texture, quantization and the spread of perturbations to neighbouring blocks. For JPEG XL, Gaborish and EPF are candidate sources of a similar effect. |
| WebP | Koptyra K., Ogiela M. R. *An Efficient Steganographic Protocol for WebP Files.* Applied Sciences 13(22), 12404, 2023. Search result only. [Article](https://www.mdpi.com/2076-3417/13/22/12404) | Uses block prediction choices and file structure. |
| JPEG 2000 | Su P.-C., Kuo C.-C. J. *Steganography in JPEG2000 compressed images.* IEEE Trans. Consumer Electronics, 2003. Abstract reviewed. [DOI](https://doi.org/10.1109/tce.2003.1261161) | Embeds in the compressed stream while taking rate control into account. |
| JPEG 2000 | Noda H., Tsukamizu Y., Niimi M. *JPEG2000 Steganography which Preserves Histograms of DWT Coefficients.* IEICE Trans., 2007. Abstract reviewed. [DOI](https://doi.org/10.1093/ietisy/e90-d.4.783) | Preserves wavelet coefficient histograms to reduce simple statistical differences. |
| Neural codecs | Huang C.-H., Wu J.-L. *Joint Image Data Hiding and Rate-Distortion Optimization in Neural Compressed Latent Representations.* MMM 2024, LNCS. Abstract reviewed. [DOI](https://doi.org/10.1007/978-3-031-53305-1_8) · [arXiv 2310.00568](https://arxiv.org/abs/2310.00568) | Embeds within a neural codec's latent representation and accounts for file size. |
| JPEG AI | Cannas E. D. et al. *Is JPEG AI Going to Change Image Forensics?* ICCV Workshops 2025. Bergmann S., Brand F., Rieß C. *Three Forensic Cues for JPEG AI Images*, 2025. Abstracts reviewed. [ICCVW DOI](https://doi.org/10.1109/iccvw69036.2025.00167) · [arXiv 2412.03261](https://arxiv.org/abs/2412.03261) · [arXiv 2504.03191](https://arxiv.org/abs/2504.03191) | Documents changes in detector behaviour under a new codec and examines forensic cues, including recompression. |

Other relevant research:

- Holub V., Fridrich J., Denemark T. *Universal distortion function for
  steganography in an arbitrary domain* (UNIWARD). EURASIP JIS, 2014.
  The cost is computed in pixels through directional wavelet filters.
  A VarDCT study can use the decoded response to a coefficient change,
  including the response at different transform sizes. [Article](https://jis-eurasipjournals.springeropen.com/articles/10.1186/1687-417X-2014-1)
- Cogranne R., Giboulot E., Bas P. *The ALASKA Steganalysis Challenge:
  A First Step Towards Steganalysis.* IH&MMSec 2019. Describes construction
  of a diverse cover corpus from RAW images. [DOI](https://doi.org/10.1145/3335203.3335726) · [Open text](https://hal.archives-ouvertes.fr/hal-02147763)
- Giboulot E., Cogranne R., Bas P. *Steganalysis into the Wild: How to Define
  a Source?* IS&T Electronic Imaging 2018. RAW processing influenced
  cover-source mismatch more than the camera itself in their experiments.
  [DOI](https://doi.org/10.2352/ISSN.2470-1173.2018.07.MWSF-318)
- Kee E., Johnson M. K., Farid H. *Digital Image Authentication From JPEG
  Headers.* IEEE TIFS 2011. A fingerprint based on quantization tables,
  Huffman tables and EXIF mapped 62% of the photos to a unique camera
  model. The review found no corresponding JPEG XL study.
  [DOI](https://doi.org/10.1109/TIFS.2011.2128309)

JPEG reconstruction retains the JPEG's original 8×8 coefficients. Existing
JPEG methods such as J-UNIWARD, UERD, and their detectors remain applicable
to those coefficients. Native VarDCT requires a separate evaluation.

### Prior work on coefficient pairs and joint distortion

The initial comparison used abstracts and secondary summaries where full text was unavailable.

| Work | Method | Relevance |
| --- | --- | --- |
| Mielikainen J. *LSB matching revisited.* IEEE SPL 13(5), 2006, doi 10.1109/LSP.2006.870357 | A function of two adjacent pixels carries the second bit. The direction of the ±1 change is chosen to obtain that bit, reducing changes at equal payload. | A pair carries a bit. The formula and change rate were taken from secondary summaries. |
| Zhang X., Wang S. *Efficient steganographic embedding by exploiting modification direction.* IEEE Comm. Letters 10(11), 2006, doi 10.1109/LCOMM.2006.060863 | A group of n pixels carries a digit in base 2n+1. The change direction also carries information (EMD). | Extends the pair to a group. |
| Westfeld A. *F5 — a steganographic algorithm.* Information Hiding 2001, LNCS 2137 | Matrix coding lets a group of nonzero AC coefficients carry several bits with one change. | A related construction for JPEG coefficients. |
| Filler T., Judas J., Fridrich J. *Minimizing embedding impact … syndrome-trellis codes* (SPIE 2010; IEEE TIFS 2011) | Cost-based syndrome-trellis coding approaches the theoretical bound. | General construction and reference method for this study. |
| Denemark T., Fridrich J. *Improving steganographic security by synchronizing the selection channel.* IH&MMSec 2015 | A Gibbs construction coordinates changes to neighbouring pixels under a joint cost. | A precedent for evaluating interactions between changes. |
| Zhang W. et al. *Decomposing joint distortion for adaptive steganography* (DeJoin), IEEE TCSVT 2017 | Decomposes joint distortion into per-position costs for use with STC. | A way to use joint costs with STC. |
| Li W. et al. *Defining joint distortion for JPEG steganography* (BBC), IH&MMSec 2018, doi 10.1145/3206004.3206008 | Coordinates changes to coefficients in neighbouring blocks according to frequency and direction to avoid discontinuities at block boundaries. The study reported a gain at large payloads. | The closest JPEG precedent for coordinated pairs. |
| Wang Y. et al., BBC++ (IEEE TCSVT 2021) and BBM (IEEE TIFS 2020) | Extend joint distortion and block-boundary preservation for JPEG. | The formulas have yet to be checked. |

CMD and J-CRFW are candidates for evaluation after the JPEG pilot.
See the [J-CRFW validation report](../../studies/jpeg/tools/stego-next/docs/J-CRFW-REPORT.md).

### Prior work on transform and rounding models

- **HEVC** uses transforms from 4×4 to 32×32. Chang et al. and Liu et al.
  model intra-frame distortion drift. Liu et al. consider 4×4 DCT and DST
  blocks. Yang et al. (IWDW 2022) were cited for adaptive visual distortion
  costs, but the underlying paper has not been checked.
- The search found no HEVC coefficient cost that explicitly depends on the
  transform block size. Related work embeds in the partition itself
  (Zhang X. et al., arXiv 2603.22850, 2026; Zhao H. et al., IEEE Access 2021)
  or detects those changes (arXiv 2602.11547). Those papers relate to the
  partition question in the [evaluation plan](#evaluation-plan).
- For side-informed costs, SI-UNIWARD uses data available before compression
  (Holub V., Fridrich J., Denemark T., EURASIP JIS 2014:1,
  doi 10.1186/1687-417X-2014-1). Denemark and Fridrich give the additive
  cost `1 − 2|e|` for changes in the direction of rounding error `e`.
  Butora and Fridrich report that ordinary SI-UNIWARD is conspicuous when
  the input has already been JPEG-compressed, and that truncation requires
  a different construction. JPEG XL rounds after the XYB conversion and
  adaptive quantization. The search found no corresponding VarDCT method.

### Search method

- [OpenAlex API](https://openalex.org), covering titles, abstracts and some full text. Its index
  includes IEEE Xplore, ACM DL (including IH&MMSec), Springer (including
  LNCS and IWDW), SPIE, IS&T Electronic Imaging, MDPI, EURASIP, arXiv,
  Zenodo, Research Square, and Chinese journals.
- [Crossref API](https://api.crossref.org) for titles.
- [arXiv API](https://arxiv.org), which returned 26–27 title or abstract matches for JPEG XL,
  none on information protection.
- Web searches, including searches restricted to IEEE Xplore, Springer,
  IS&T Electronic Imaging, and MDPI.
- GitHub repository and code searches.
- Google Scholar and DBLP were blocked by bot checks; Semantic Scholar
  search returned 429, but individual DOI records were accessible.
  ACM DL and Adobe returned 403, and Springer required a cookie.
  CNKI was not searched.

The local research archive contains the query scripts. The study entries above identify whether the review used a full text, an abstract or a search result.

**JPEG XL queries.** "JPEG XL steganography", "JPEG XL steganalysis", "JXL steganography", "JPEG XL data hiding", "JPEG XL information hiding", "JPEG XL watermarking", "JPEG XL reversible data hiding", "JPEG XL forensics", "JPEG XL image forensics", "JPEG XL double compression", "JPEG XL recompression detection", "JPEG XL compression history", "JPEG XL anti-forensics", "JPEG XL covert channel", "JPEG XL robust steganography", "JPEG XL lossless JPEG recompression steganography", "JPEG XL modular mode watermark", "JPEG XL encryption", "JPEG XL tamper", "JPEG XL authentication", "JPEG XL adversarial", "JPEG XL provenance", "JPEG XL codec identification", "JPEG XL encoder identification", "JPEG XL encoder fingerprint", "JPEG XL quantization estimation", "JPEG XL compression parameter estimation", "PRNU JPEG XL", "camera identification JPEG XL compression", "copy-move forgery JPEG XL", "synthetic image detection JPEG XL compression robustness", "VarDCT", "VarDCT steganography OR steganalysis", "variable block size transform steganography", "JPEG XL" combined with "J-UNIWARD"/"UERD"/"adaptive steganography". Chinese-language queries combined JPEG XL with the local equivalents of steganography, steganalysis, information hiding, and watermarking. Russian-language queries used the local equivalents of “JPEG XL steganography” and “JPEG XL steganalysis.” GitHub queries: "jxl steganography", "jpeg xl steganography", "jpegxl steganography", "jxl stego", "jpeg-xl stego", "jxl watermark", "jxl steganalysis", "jxl hide data", "vardct", "libjxl embed message".

**Queries for related formats and methods.** "HEIF image steganography", "HEVC intra frame steganography transform coefficients", "transform block decision steganography HEVC", "intra prediction mode steganography HEVC adaptive", "AV1 steganography", "AV1 video data hiding", "AV1 intra steganography", "AVIF steganography", "WebP adaptive steganography", "WebP steganalysis", "JPEG2000 steganography", "JPEG 2000 steganalysis", "steganography learned image compression latent", "compressed domain steganography neural image codec", "JPEG AI steganography", "JPEG AI forensics", "neural image codec watermarking robustness".

### Search limitations

- Google Scholar, DBLP and Semantic Scholar search were unavailable for
  the reasons recorded under [Search method](#search-method). OpenAlex, Crossref and web search provided
  substitute coverage. CNKI was not searched.
- IEEE Xplore, ACM DL, Springer and Adobe sometimes blocked access.
  The entries distinguish full text from abstracts and search results.
- Publications from November or December 2026 may not yet have appeared
  in the indexes, although OpenAlex already listed the November 20
  double-compression study. Closed reports, theses, and articles using
  different search terms could also have been missed.
- The December 8 link check returned mostly HTTP 200. IEEE DOIs returned
  202, ACM and IS&T 403, IEICE 405, Adobe Help, Altera, SourceForge and UNICT
  403, and the App Store 429. The DOI records were also checked in OpenAlex.
- The sources and encoder survey relies primarily on documentation, code and forum reports.
  Forum evidence is identified where used.

A manual follow-up search in Google Scholar, DBLP, Semantic Scholar and CNKI remains open.

## References

- Mielikainen 2006: [scilit](https://www.scilit.net/publications/33559847f2e328355b2b86fd16993b63)
- Zhang, Wang 2006: [PDF](https://staff.emu.edu.tr/alexanderchefranov/Documents/CMSE492/ZhangIEEECL2006.pdf)
- F5: [typeset](https://typeset.io/pdf/f5-a-steganographic-algorithm-4axbc844s4.pdf)
- STC: [PDF](https://dde.binghamton.edu/filler/pdf/Fill10spie-syndrome-trellis-codes.pdf)
- Denemark, Fridrich 2015: [DBLP](https://dblp.dagstuhl.de/rec/conf/ih/DenemarkF15.html)
- BBC 2018: [AMiner](https://aminer.org/pub/5b3d987b17c44a510f7fb276/defining-joint-distortion-for-jpeg-steganography).
  BBC++: [DBLP](https://dblp.uni-trier.de/rec/journals/tcsv/WangLZYLY21.html)
- HEVC CU partitioning: [arXiv 2603.22850](https://arxiv.org/abs/2603.22850)
- SI-UNIWARD: [DOI](https://www.doi.org/10.1186/1687-417X-2014-1).
  Rounding-based cost: [arXiv 2107.13151](https://arxiv.org/pdf/2107.13151).
  Butora and Fridrich: [NSF](https://par.nsf.gov/servlets/purl/10301790),
  [truncation study](https://janbutora.github.io/assets/pdfs/TruncSource_v7.pdf).
- VarDCT and the transform map: [libjxl overview](https://github.com/libjxl/libjxl/blob/main/doc/xl_overview.md).

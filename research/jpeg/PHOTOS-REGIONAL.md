# Regional surveys of camera-original photo sources

The November 11, 2026 follow-up sought full-size camera JPEGs from varied phones, with documented provenance, research-use terms and practical access. The search concentrated on Russia, Germany, China, Japan, Taiwan and the Philippines, with additional leads from other regions. The [smartphone survey](PHOTOS.md) and [dedicated-camera survey](CAMERAS.md) cover previously examined sources.

The local archive retains papers and API responses under `research/regional/`. Nothing larger than a paper PDF was downloaded.

## Findings

The search identified no additional collection that combined comparable device coverage, image counts and documented native JPEG provenance. A 2021 Chinese review cites Dresden, VISION and the 2018 IEEE camera-model set ([Signal Processing review](https://signal.ejournal.org.cn/fileXHCL/journal/article/xhcl/HTML/2021/12/2021-12-2302.html)). Russian camera-identification papers examined in the survey used Forchheim. The Japanese and Taiwanese work examined used Dresden or private collections. The search in the Philippines returned no suitable dataset. The table records each source's usable formats, device coverage and access limits.

## Summary table

| Source | Region, institution | Devices (models) | Example devices | Images | Camera-original JPEG? | Licence | Access | Size | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| **sns-homogenization-forensics-dataset** | China (Zhu Ningxian), Zenodo 2026 | 9 "devices", loosely named | Honor V20; "Honor V200" unclear | 3,104 (≈1,040 originals + QQ + Weibo copies) | Called "Normal/Unprocessed"; not verified | CC BY 4.0 | Zenodo, no login | 4.1 GB | Small. Useful only as a QQ/Weibo recompression test |
| **SQAD** | Singapore/Switzerland/Germany (NUS, ETH, Uni Würzburg), ICCV 2023 | 29 (28 phones + Canon 70D) | P30 Pro, Galaxy S10, Note20, Pixel 6, Realme X7 Pro, OPPO A92S | 3,017 | Camera file names kept; originality not stated | not stated | direct HTTP, no login | 10.7 GB | A few hundred images from the six listed models |
| **PhotoNecf** | China (Ant Group), WWW 2023 | 30 (15 iPhone, 15 Android) | models unnamed in the examined text | 2,941 | No: DNG RAW only | CC BY 4.0 | Zenodo, no login | 64.9 GB | Only if we render our own JPEGs from RAW |
| **FODB (Forchheim)**, new access facts | Germany (FAU Erlangen), MMForWild 2020 | 27 (25 models) | Moto G8 Plus only; newest others Pixel 3, P20 lite | 3,851 originals + 5 social-media copies each (23,106 total) | Yes, highest resolution and JPEG quality | research only, no redistribution | direct HTTP, no login | 21.3 GB | Candidate scene-matched control set |
| Daxing, new access facts | China (Beijing Jiaotong Univ.), IEEE Access 2019 | 90 (22 models, 5 brands) | iPhone 6–7 Plus, P10 Plus, OPPO R11, Vivo X9, Xiaomi 4A | 43,400 | "copied from smartphones without postprocessing" | repo GPL-3.0; data licence not stated | Baidu Netdisk only (code `2024`) | not stated | Older phone generation. Dataset terms require verification |
| MIDV-2020 | Russia (Smart Engines), 2021 | 2 | iPhone XR, Galaxy S10 | 1,000 photos | JPEG 2268×4032; re-encoding not stated | not stated in the examined sources | FTP + HTTP mirror | — | No: two phones, ID-document scenes |
| HaGRID v2 | Russia (Sber), 2022/2024 | unknown, crowd phones, PCs, tablets | unknown | 1,086,158 | No: "FullHD", min side 1080 px in 90 % | CC BY-SA 4.0 variant | direct HTTP, no login | 1.5 TB | No: resized, no device labels, people's faces |
| IStego100K DS-Test | China (Tsinghua), IWDW 2019 | phones of 30+ people | unknown | 11,809 | No: cropped and resized to 1024×1024 | not stated | Google Drive / Baidu | ≈50 GB (whole set) | No |
| SCGC | China, Photogrammetric Record 2025 | 63 models, 7 brands | likely many, not checked | 19,852 | checkerboard shots only | not stated | Baidu only | — | No: calibration boards, not scenes |
| Unofficial Dresden + Forchheim mirror | Hugging Face user `xenon9`, 2026 | Dresden + FODB | — | — | as the originals | none stated | HF, no login | 128.4 GB | Only if the Dresden host stays down; verify hashes |
| PRNU-Bench full set, new access facts | Romania (Univ. Bucharest), 2025 | 126 sensors | iPhone 12–15, Note 10+ (from PHOTOS.md) | ≈12,980 | No: PNG | CC BY-SA 4.0 | HF `unibuc-cs/PRNU`, no login | 61.1 GB | No for JPEG steganalysis |
| Nothing found | Japan, Taiwan, Philippines; OpenDataLab, ModelScope, AI Studio, ScienceDB | — | — | — | — | — | — | — | — |

## China

### sns-homogenization-forensics-dataset (new)
- [Zenodo 18136670](https://zenodo.org/records/18136670) (DOI 10.5281/zenodo.18136669), 2026-02-03, creator Zhu Ningxian, **CC BY 4.0**. It supports the paper "Device-Aware SNS Processing with Confidence Calibration"; I found no DOI for the paper.
- Per its README: device_001 "Xiaomi Redmi" 419 images, Honor V9 417, Honor V20 501, "Honor V200" 354, "Apple iPhone" 300, "Samsung Galaxy" 300, "Motorola" 300, Sony NEX-7 300, one unnamed device 213. About a third of each set is "view_000 (Normal/Unprocessed)"; the rest are copies sent through **QQ** and **Sina Weibo**.
- Caveats. Exact models are not given. "Honor V200" is not a model name I can match. The Samsung, Motorola and Sony NEX-7 sets at exactly 300 images each match the camera list of the 2018 IEEE Signal Processing Cup, so they are probably borrowed from that set. That is my inference, not stated. I did not check EXIF or quantisation tables.
- Access: nine per-device ZIPs on Zenodo (0.27–0.74 GB each), direct `…/files/device_00N.zip/content` URLs, no login.
- Value: too few originals to train on. The QQ and Weibo copies are the one thing no other set here has, so they could serve as a robustness test for Chinese messaging-app recompression.

### PhotoNecf (new; RAW only)
- Paper: Qian et al., "Web Photo Source Identification based on Neural Enhanced Camera Fingerprint", WWW 2023, [DOI 10.1145/3543507.3583225](https://doi.org/10.1145/3543507.3583225), [arXiv 2302.09228](https://arxiv.org/abs/2302.09228). Code: [GitHub PhotoNecf](https://github.com/PhotoNecf/PhotoNecf), MIT, "Copyright (c) 2023 Ant Grooup".
- Data: "1,665 photos taken from 15 iPhone cameras and 1,276 photos taken from 15 Android cameras, both in RAW format" (paper). Zenodo: [part I, iPhone, 1,665 DNG, 17.95 GB](https://zenodo.org/records/7627409) and [part II, Android, 1,276 DNG, 46.9 GB](https://zenodo.org/records/7627647), **CC BY 4.0**, no login. File names are hashes; models are not named in the parts of the paper I read.
- Value: no phone-written JPEGs. Developing these RAW files to JPEG would produce a separate cover source.

### Daxing (known; new access facts)
- Paper: Tian et al., IEEE Access 7 (2019) 101046–101053, [DOI 10.1109/ACCESS.2019.2928356](https://doi.org/10.1109/ACCESS.2019.2928356). A free copy is on the [BJTU lab server](http://mepro.bjtu.edu.cn/res/papers/2019/Daxing%20Smartphone%20Identification%20Dataset.pdf) over plain HTTP (HTTPS refused).
- Repository: [github.com/xyhcn/Daxing](https://github.com/xyhcn/Daxing), repo licence GPL-3.0, which covers the repository; no separate data licence is stated. Download is a single Baidu Netdisk share, `pan.baidu.com/s/1bXfgR1bX7qQvD5LcXyTjfA?pwd=2024`, fetch code `2024`.
- Content: 43,400 images and 1,400 videos from 90 phones, 22 models, 5 brands (Huawei, Apple, OPPO, Vivo, Xiaomi). Each phone shot at least 482 images of eight fixed campus scenes (sky, grass, stone, trees, stairs, printer, walls) in Default mode, flash off. The README says the images were "directly copy from smartphones without postprocessing".
- Models named in the paper's Fig. 3: Huawei P10 Plus, iPhone 6, 6s, 6s Plus, 7 Plus, OPPO R11, Vivo X9 (Plus), Xiaomi 4A. The full model table is an image in the PDF, which I did not transcribe. All are 2016–2017 phones.
- Value: the most devices per model of any set (for example 13 iPhone 6s), but the phones are too old and the scenes too repetitive. No.

### Other Chinese items, ruled out
- **IStego100K** (Yang et al., IWDW 2019, [arXiv 1911.05542](https://arxiv.org/abs/1911.05542), [GitHub](https://github.com/YangzlTHU/IStego100K)). Its DS-Test set holds "daily photos taken by more than 30 people using their mobile phones", but every image was cut to a square and resized to 1024×1024. Not originals.
- **SCGC** (Yang et al., Photogrammetric Record 2025, [DOI 10.1111/phor.70000](https://doi.org/10.1111/phor.70000), [GitHub](https://github.com/SustainData/SCGC)): 19,852 photos of a 6×9 checkerboard from 63 phones of 7 brands. Baidu only, and flat checkerboards are poor covers.
- **SPAQ** (already ruled out in PHOTOS.md): re-checked. The supplement's device list runs from the iPhone 6/6s Plus to the Xiaomi Mi 6 and MIX 2, and the paper says the images were downsampled for the study ([CVPR 2020 paper](https://openaccess.thecvf.com/content_CVPR_2020/papers/Fang_Perceptual_Quality_Assessment_of_Smartphone_Photography_CVPR_2020_paper.pdf)).
- A personal self-built phone dataset on [Gitee lwgaoxin/source-camera-identification](https://gitee.com/lwgaoxin/source-camera-identification): Baidu link only, no models, counts or licence stated.
- Liang, Gao and Xu (China People's Public Security University), FSI: Digital Investigation 2025, [DOI 10.1016/j.fsidi.2025.301991](https://doi.org/10.1016/j.fsidi.2025.301991): smartphone PRNU study. The publisher page returned 403, so I could not check whether it releases data.
- Chinese platforms. [OpenDataLab](https://opendatalab.com/) (its own search API, 16 keywords such as camera and digital forensics in Chinese, PRNU, EXIF, Dresden, SPAQ and Daxing), [ModelScope](https://www.modelscope.cn/) (14 keywords), Baidu [AI Studio](https://aistudio.baidu.com/datasetoverview) and CAS [ScienceDB](https://www.scidb.cn/) returned no camera-forensics or camera-original photo sets. ModelScope's hits were commercial Datatang listings for speech and OCR. Downloads on OpenDataLab and AI Studio need an account in any case.

## Russia

- **MIDV-2020** (Smart Engines, Moscow; Bulatov et al., [arXiv 2107.00396](https://arxiv.org/abs/2107.00396)). 1,000 photos of mock identity documents, half shot with an Apple iPhone XR and half with a Samsung S10, stored as JPEG at 2268×4032. Mirrors: `ftp://smartengines.com/midv-2020` and the [L3i page](http://l3i-share.univ-lr.fr/MIDV2020/midv2020.html). Neither the paper nor the mirror page I read gives a data licence. Two phones and document-on-table scenes: not useful.
- **HaGRID / HaGRIDv2** (SberDevices; [arXiv 2206.08219](https://arxiv.org/abs/2206.08219), [GitHub](https://github.com/hukenovs/hagrid)). 1,086,158 gesture photos from 65,977 people, "primarily from Russia", collected through Yandex.Toloka and ABC Elementary on "smartphones, personal computers, and tablets". The paper describes them as "predominantly FullHD", with a minimum side of 1,080 px for 90 % of images, so they were resized. No device labels, faces in every frame, licence a "variant" of CC BY-SA 4.0. Archives are plain HTTP on SberCloud (37–63 GB each, 1.5 TB in total). Not usable.
- **LDN dataset** (Kerov et al., MEPhI, J. Forensic Sci. 2026, [DOI 10.1111/1556-4029.70428](https://doi.org/10.1111/1556-4029.70428)): 4,387 flat, dark and natural images from three cameras. The publisher page returned 403, so models and release are unverified. Too few devices in any case.
- Russian camera-ID work I found trains on FODB rather than local data: Denisova (Samara University, ITNT 2023, [DOI 10.1109/ITNT57377.2023.10139196](https://doi.org/10.1109/ITNT57377.2023.10139196)) and Sineva and Tkachev (MTUCI, 2024, [DOI 10.1109/IEEECONF60226.2024.10496726](https://doi.org/10.1109/IEEECONF60226.2024.10496726)).
- Russian-language searches for camera, smartphone, PRNU, noise fingerprint, and dataset turned up only commercial forensic-expertise sites. One claims a "Federation of Forensic Experts" PRNU base of 500+ models; it is not public and the claim is unverified.

## Germany

### Forchheim Image Database, FODB (known; new access facts)
- The earlier note could not open the server. In a browser the directory [faui1-files.cs.fau.de/public/mmsec/datasets/fodb/](https://faui1-files.cs.fau.de/public/mmsec/datasets/fodb/) lists `part01.zip` 5.4 GB, `part02.zip` 7.0 GB, `part03.zip` 8.9 GB and a README. No login is needed.
- **TLS:** the server sends only its leaf certificate (issuer "GEANT TLS ECC 1"), so curl fails with exit 60. A script should add the GEANT TLS ECC 1 intermediate to its trust bundle rather than turn verification off.
- **Licence** (README): free "for research purposes"; no modification, commercial use or redistribution "without a formal agreement with the authors"; cite Hadwiger and Riess 2021 ([DOI 10.1007/978-3-030-68780-9_40](https://doi.org/10.1007/978-3-030-68780-9_40)).
- Content: 143 scenes, each shot by all 27 phones, so scene-matched across devices (27 × 143 − 10 = 3,851 originals). Each image exists as the camera-native JPEG plus Facebook, Instagram, Telegram, Twitter and WhatsApp copies. Phones were set to "the highest available resolution and the highest available JPEG quality" (paper).
- Devices (paper Table 1, [arXiv 2011.02241](https://arxiv.org/abs/2011.02241)) date from 2008 to 2019. The newest are the Motorola G8 Plus (10/2019), Pixel 3 (11/2018), Huawei P20 lite and Galaxy A6 ×2 (2018); the oldest is the iPhone 3. Little in the 2019+ range.
- Value: a scene-matched test of cross-device generalisation for the phone generations represented.
- Other folders on the same server: `ROODROSI.zip` (271 GB, 2024) appears to belong to "Reliable Out-of-Distribution Recognition of Synthetic Images" ([J. Imaging 2024](https://doi.org/10.3390/jimaging10050110)); the link is my inference from the acronym. `ucid.zip` is the old UCID set. Neither is relevant.

### SQAD (new)
- Fang, Ignatov, Zamfir and Timofte, ICCV 2023 ([paper](https://openaccess.thecvf.com/content/ICCV2023/papers/Fang_SQAD_Automatic_Smartphone_Camera_Quality_Assessment_and_Benchmarking_ICCV_2023_paper.pdf), [GitHub aiff22/SQAD](https://github.com/aiff22/SQAD)). Affiliations: NUS, ETH Zurich, University of Würzburg.
- 3,017 natural indoor and outdoor photos from 29 devices. By brand: Samsung 7 devices/786 images, Sony 7/709, HTC 3/358, Huawei 2/169, Google 2/177, LG 2/239, Nokia 2/238, OPPO 1/88, Realme 1/90, ASUS 1/114, Canon 70D 1/49.
- Newer models: Huawei P30 Pro, Galaxy S10, Galaxy Note20, Pixel 6, Realme X7 Pro, OPPO A92S. The rest go back to the Sony Ericsson W810 and Nokia N79.
- Format: JPEG with camera-style names (for example `P_20000102_085109.jpg`). The paper says it uses the phones' sRGB output, but it does not say the files are untouched.
- Access: one ZIP, [download.ai-benchmark.com/…/sqad.zip](https://download.ai-benchmark.com/s/jJem6XJg4asSSHf/download/sqad.zip), HTTP 303 to a 10,661,943,128-byte file, no login. No licence is stated on the page or in the README.
- Value: small. It might add 400–500 images from six 2019–2021 models if their EXIF and quantisation tables check out.

### Other German items
- **Unofficial mirror** [huggingface.co/datasets/xenon9/dresden-forchheim-archives](https://huggingface.co/datasets/xenon9/dresden-forchheim-archives): `dresden.zip` in 13 parts and `forchheim.zip` in 4, 128.4 GB, no licence, no provenance. It is a no-login route to Dresden while the official host is unreachable. Check against official hashes and Dresden's own terms before use.
- [Zenodo 15038529](https://zenodo.org/records/15038529) titled "Forchheim Image Dataset" is a one-page advert PDF from the data vendor GTS.ai, not a mirror.
- **KonIQ-10k** and **UHD-IQA** (Univ. Konstanz) are resized: KonIQ ships 1024×768 images ([page](https://database.mmsp-kn.de/koniq-10k-database.html)), and UHD-IQA images are Pixabay photos "downscaled to a width of 3840px" ([page](https://database.mmsp-kn.de/uhd-iqa-benchmark-database.html)).
- Klier and Baier (Universität der Bundeswehr München) published four source-camera papers in 2024–2026 ([example](https://doi.org/10.1016/j.fsidi.2026.302064)). I found no dataset of their own; their modern-phone results seem to rest on the Florence "PrnuModernDevices" set. Their full texts did not load for me, so this is unverified.

## Japan
The search identified no public release. Japanese camera-ID papers evaluate on Dresden or on private sets: Univ. of Aizu ([Tomioka lab page](https://u-aizu.ac.jp/~ytomioka/research/image_forensics.html); [DOI 10.1109/SMC.2019.8914375](https://doi.org/10.1109/SMC.2019.8914375); [DOI 10.1109/ICAST51195.2020.9319471](https://doi.org/10.1109/ICAST51195.2020.9319471)), UEC/Meiji/NEC ([DOI 10.1007/978-3-030-95398-0_7](https://doi.org/10.1007/978-3-030-95398-0_7)), and Univ. of Osaka (network cameras, [DOI 10.1109/ICASSP55912.2026.11462055](https://doi.org/10.1109/ICASSP55912.2026.11462055)). Japanese-language searches (camera identification, PRNU and capture-device identification, including J-STAGE) returned no dataset. Not checked: SIGNATE competitions and photo-sharing sites such as Photozou.

## Taiwan
The search identified no public release. The Central Police University (Wen-Chao Yang) built a set of 15 Apple phones with copies sent through LINE ([CISP-BMEI 2020, DOI 10.1109/CISP-BMEI51763.2020.9263557](https://doi.org/10.1109/CISP-BMEI51763.2020.9263557)); I found no release. Traditional-Chinese searches (source-camera identification, camera fingerprint and dataset) returned only foreign sets. Not checked: the national thesis database in Taiwan.

## Philippines
The survey identified no qualifying dataset. OpenAlex lists no Philippine camera-identification or steganalysis dataset paper, and DataCite returns nothing for smartphone images with the Philippines. Philippine image sets I came across are task sets (crops, fish, banknotes) with no device focus.

## Additional sources
- **PRNU-Bench, full set now public**: [huggingface.co/datasets/unibuc-cs/PRNU](https://huggingface.co/datasets/unibuc-cs/PRNU), not gated, CC BY-SA 4.0, about 12,980 files, 61.1 GB, laid out as `camera_N/view_M/capture_NNNNNN.png`. It is **PNG**, so it is no use for JPEG steganalysis. PHOTOS.md said only a small Drive subset existed.
- **SCI30 on Hugging Face** (`rijal028/sci30-phone-cameras-100-raw`) is only a 100-image sample (0.37 GB, no licence), not a mirror.
- **"A New Hope for PRNU on Modern Smartphones?"** ([arXiv 2610.25438](https://arxiv.org/abs/2610.25438), ENS Paris-Saclay et al., October 2026) uses Pixel 10 Pro and Pro XL, Galaxy S25 Ultra and iPhone 17 Pro Max images from 10 users per model and software version. The paper mentions no data release.
- **NINJA** (Jordan, [Mendeley v6h45zb75c](https://data.mendeley.com/datasets/v6h45zb75c/2), CC BY 4.0, 2026): a JPEG steganalysis set built from camera, WhatsApp, social-media, screenshot and web sources, with J-UNIWARD/J-MiPOD/UERD stegos. The camera part is not described in detail. Not checked in depth.

## Search coverage
- Web searches in Russian, German, simplified and traditional Chinese, and Japanese; the search engine is US-centred and returned few local pages.
- OpenAlex queries filtered by institution country (RU, DE, CN, JP, TW, PH) for camera identification, PRNU, source camera and steganalysis, 2017–2026.
- DataCite queries across Zenodo, figshare, Mendeley, IEEE DataPort, ScienceDB and Kaggle DOIs.
- Hugging Face, ModelScope, OpenDataLab, AI Studio and ScienceDB site searches.
- arXiv API for camera-ID dataset papers.

## Not verified
- EXIF, quantisation tables and real originality of the sns-homogenization, SQAD and MIDV-2020 JPEGs: not downloaded.
- PhotoNecf device models.
- Daxing's full 22-model table (an image in the PDF).
- Data release of the MEPhI LDN set and the Chinese People's Public Security University study (publisher 403).
- Whether a Baidu share (Daxing, SCGC, ForensiCam) can be fetched from a foreign server without a Baidu account.
- Licence of the unofficial Hugging Face Dresden mirror.

# Camera-original smartphone JPEG sources

The study considers full-size JPEGs from any smartphone brand or model.
Eligibility depends on capture provenance, file properties and the terms of
use. Whole frames allow matched detector windows to be extracted from
original photographs and the corresponding writer outputs.

The November 10, 2026 survey concentrated on recent iPhone and Galaxy
models and recorded other sources where available. The candidate roster
and its rights status are documented with the [input manifests](../../studies/jpeg/data/README.md). A follow-up covers [additional sources](PHOTOS-REGIONAL.md).

The observations distinguish provider documentation from local checks. Probe records are retained in the local archive under `research/raw/`.

## Candidate sources

| Source | Example models or device coverage | Natural images per model or device | Native JPEG? | Licence | Access | Size |
|---|---|---|---|---|---|---|
| **CSAFE MCSIDB** (in use) | iPhone 11 Pro, 12 Pro, 14 Pro; Note10, S20 FE, S21/S21 FE | ~4,000 (10 devices × 4 cameras × ~100) | Yes. iPhones set to "Most Compatible" | CC BY 4.0 | figshare, no login | 132.7 GB |
| **FloreView** (in use) | iPhone 12, 13 mini; S10, S10+, S20+, S21+ | ~107 per device | Samsung yes. iPhone 12 JPEGs are paired with HEIC files and the export path is unverified (see below) | CC BY-SA 4.0 | wget list, no login | 126 GB |
| **SCMI30-IITRPR** (new) | iPhone 11, 12 mini, 12, 13, 15; S20+, S20 FE, S21 FE | ≥150 random + 52 natural (+ textures and objects) | Unknown for iPhones | CC BY-NC-ND 4.0 | Kaggle (see note) | 35.6 GB |
| **ForensiCam-215K** (new) | iPhone 12 ×6, 13 ×3, 14 ×3, 14 Pro ×2, 14 Pro Max ×3, 15 ×1; S22 ×1 | not stated | Format not stated | not stated | Baidu Netdisk only | not stated |
| **Wikimedia Commons** (new) | Multiple brands. Survey examples include 8,795 iPhone 12 Pro files and 12,558 Galaxy S25 Ultra files | 100s to 1000s, but most are edited | Must be filtered per file | per-file CC | direct HTTP + API, no login | open |
| PRNU-Bench | iPhone 12, 13 Pro, 14 Pro, 15; Note 10+, "S10 Edge+" | ~100, all of one office | not stated | not stated | Google Drive subset only | — |
| edltauSCI | Galaxy S24; iPhone 13 Pro Max and 17 Pro as HEIC | 17 | Samsung JPEG, iPhones HEIC | CC BY 4.0 | Zenodo | 0.23 GB |
| PrnuModernDevices | 22 anonymised phones (C01–C22) | 10 | not stated | CC BY-SA 4.0 | wget | small |
| FODB, Daxing, SOCRatES, StegoAppDB, UNIFI HDR, IMAGINE, SPAQ, PIQ23, SCIMD-6/17, LAION-Mobile, RAISE, Dresden | See individual entries below | — | — | — | — | Excluded or deferred in the initial survey |

CSAFE was the strongest documented source of native iPhone JPEGs in this survey. SCMI30 was identified for eligibility and rights review because it adds more models (iPhone 13 and 15, S20+), about 300 full-size JPEGs per model, one 35.6 GB ZIP. Commons can cover the newest phones (iPhone 15/16, S23–S25), but only after strict filtering for originals. ForensiCam has the best model coverage but is behind Baidu.

## Details

### CSAFE Multi-camera Smartphone Image Database (MCSIDB)
- Record: [figshare 26932084](https://figshare.com/articles/dataset/CSAFE_Multi-camera_Smartphone_Image_Database/26932084), DOI 10.25380/iastate.26932084.v1, v1, 2024-09-25, **CC BY 4.0**. Read from the [figshare API](https://api.figshare.com/v2/articles/26932084).
- Files: `iPhone11.zip` 20.55 GB, `iPhone12.zip` 26.72 GB, `iPhone14.zip` 20.43 GB, `note10.zip` 28.83 GB, `s20.zip` 18.62 GB, `s21.zip` 17.59 GB, readme PDF. Total 132.7 GB (figshare API).
- Exact models, from the readme (copy in `tmp/stego-compare/csafe-readme.txt`, from the [readme PDF](https://ndownloader.figshare.com/files/48991843)):
  - iPhone 11 Pro, 12 Pro and 14 Pro, ten devices each, on iOS 15.6 to 16.2.
  - "s20" is actually the **S20 FE 5G** (SM-G781U1/V).
  - "s21" mixes the **S21 FE** (SM-G990U/W) and the **S21 5G** (SM-G991U1). The firmware column of two devices disagrees with the model column.
  - "note10" is the Note 10 (SM-N9700/N970U/N970U1).
  - Total 49,543 JPEGs. Each camera (front, tele, wide, ultra-wide) has 100 flat-field shots and about 100 natural shots. Collected June 2023 to May 2024.
- Originality: file names are the phone's own (`IMG_####.JPG`, `YYYYMMDD_hhmmss.jpg`). The iPhones were set to **Formats: Most Compatible** with ProRAW off, so they wrote native JPEG. The Samsungs had **HEIF pictures: Off**. Not documented: how files were copied off the phones (the readme only says "downloaded … to a computer").
- Settings that differ from casual use: Smart HDR **Off** on the 11 Pro and 12 Pro, HDR (rich tone) **Off** on the Samsungs, Live Photo off, 4:3, Scene optimizer off. Detectors trained here see less HDR processing than real-world default photos.
- JPEG quality: not documented.
- Access note (my probe): `ndownloader.figshare.com` redirects to an S3 URL signed for 10 s (`X-Amz-Expires=10`). Each range read needs a fresh redirect. `s3-eu-west-1.amazonaws.com` does not resolve inside this laptop's sandbox, but it should work from a rented server.

### FloreView (already used): one caveat found
- [readme](https://lesc.dinfo.unifi.it/FloreView/readme.md): 46 phones, 126 GB, `wget -i FloreView_Dataset.txt`, **CC BY-SA 4.0**. Paper: [IEEE Access 2023](https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber=10271281).
- Devices counted in the initial survey (list `tmp/steganalysis-review/datasets/lists/floreview-nat.txt`): iPhone 12 (D37), iPhone 13 mini (D14), S10 (D44), S10+ (D30), S20+ (D25), S21+ (D17). About 104 to 108 natural JPEGs each.
- **iPhone 12 capture provenance.** The [D37 statistics CSV](https://lesc.dinfo.unifi.it/FloreView/Statistics/images/D37_images.csv) lists 141 HEIC and 142 JPEG files. All 142 JPEGs share an `IMG_####` number and capture time with a HEIC, for example `IMG_6736.HEIC` and `IMG_6736.JPG`, both 2022:05:22 12:23:07. The matched pairs suggest the JPEGs may be exports of their HEIC counterparts. The dataset does not document the conversion path.
- The iPhone 13 mini originals were renamed (for example `10381.JPG`), so their path off the phone is unclear.
- Quality from our own census (`tmp/stego-compare/census.json`, non-standard tables): iPhone ≈ Q94; S10/S10+/S20+/S21+ ≈ Q96–97.

### SCMI30-IITRPR (new, recommended to add)
- Metadata from the [Kaggle API](https://www.kaggle.com/api/v1/datasets/view/goyalpuneet/sci30iitrpr) (dataset DOI [10.34740/kaggle/dsv/7589186](https://doi.org/10.34740/kaggle/dsv/7589186)), updated 2024-02-08. Paper: [Authorea preprint](https://authorea.com/users/746056/articles/718512-scmi30-iitrpr-smartphone-camera-model-identification-dataset-comprising-both-similar-and-random-content-image-sets) (it returned 403 to me, so not read).
- Examples reviewed: iPhone 11 (iOS 16.6), iPhone 12 mini (16.2), iPhone 12, 13 and 15 (17.2); Galaxy S20+ (4032×2268), S20 FE, S21 FE. 30 phones in all, one device per model.
- Per model: at least 150 "random" scenes shot by owners (5,287 in total), plus 42 texture, 44 object, 15 colour, 2 blank and **52 natural** "similar" shots.
- "Images are captured in default auto-settings … HDR" and "saved in the existing jpg format". The page does not say whether the iPhones were set to Most Compatible or their HEIC was converted. Check EXIF and quantisation tables before trusting the iPhone files.
- **CC BY-NC-ND 4.0**, research and education only. One archive, 35.6 GB.
- Access: the [Kaggle API docs](https://github.com/Kaggle/kaggle-api/blob/main/docs/README.md) say an account and token are needed. My unauthenticated request to `https://www.kaggle.com/api/v1/datasets/download/goyalpuneet/sci30iitrpr` nonetheless returned **302 to a signed `storage.googleapis.com/.../archive.zip` URL valid 3 days** (observed 2026-11-10; nothing downloaded). This may change, and Kaggle's terms may still expect an account. Not checked: whether that signed URL accepts HTTP range requests, which would allow reading the ZIP lazily as we do with CSAFE.

### ForensiCam-215K (new; best model coverage, hard to fetch)
- Source: [GitHub README](https://github.com/dswdsw21072/ForensiCam-215K), ICASSP 2025 paper ([DBLP](https://dblp.uni-trier.de/rec/conf/icassp/Du0BJSP25.html)).
- Content: 215,901 items from 130 phones (80 models, 10 brands). The Apple and Samsung devices are listed in the table above; most of the rest are Chinese brands.
- Natural images were shot in Default, Night, HDR, HIGH-RES, AI and Filter modes on the main, wide and tele cameras.
- Not stated anywhere: image counts per device, JPEG or HEIC, licence (only "open-source and freely available"), total size.
- Download is only `pan.baidu.com/s/1FftQX9CvUOVAH1HWPRN--w` (code `dsw6`). There is no HTTP, Zenodo or Drive mirror. I did not verify whether a Baidu share can be fetched from a foreign Linux server without a Baidu account.

### Wikimedia Commons "Taken with …" categories (new; fills 2023–2025 models)
- File counts per category, from the Commons API on 2026-11-10 (direct files only):
  - iPhone: 11 1,158; 11 Pro 2,319; 11 Pro Max 4,061; 12 903; 12 Pro 8,795; 12 Pro Max 1,390; 13 2,736; 13 Pro 1,631; 13 Pro Max 2,846; 14 1,194; 14 Pro 1,811; 14 Pro Max 1,030; 15 298; 15 Pro 826; 15 Pro Max 1,349; 16 Pro 1,890; 16 Pro Max 627.
  - Galaxy: S10 1,164; S10+ 189; S20 150; S20 FE 756; Note 10 115; S23 5,055; S23 Ultra 2,545; S24 1,258; S24 Ultra 4,727; S25 Ultra 12,558.
  - Some names (S21, S22 Ultra) did not exist under this pattern.
- No login is needed. Files come from `upload.wikimedia.org`. The API is rate-limited ([rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits)); it throttled me after about 10 quick calls, so send a descriptive User-Agent and go slowly.
- **Most files are edited.** In a 50-file sample of "Taken with iPhone 14 Pro", only 15 kept an iOS `Software` tag; 28 went through Lightroom or Photoshop or lost the tag, and few had native 4032×3024 size. In "Taken with Samsung Galaxy S23", 15 of 50 kept a firmware `Software` tag (10 from one uploader).
- Filter by `Software` equal to a firmware or iOS version, native dimensions, the phone's own quantisation tables, and no editing tags.
- Commons accepts no HEIC ([file types](https://commons.wikimedia.org/wiki/Commons:File_types) lists only SVG, PNG, JPEG, WebP, TIFF, GIF and XCF). Every iPhone file there is therefore JPEG by some route: shot as Most Compatible, or converted by iOS when shared ([Apple: sharing or transfer "might" convert to JPEG](https://support.apple.com/en-us/116944)). I know of no verified test that tells the two apart.
- File pages give the applicable licenses and attribution. Confirm terms for the intended use and redistribution per file.

### Smaller or partial sets
- **PRNU-Bench** ([arXiv 2509.17581](https://arxiv.org/abs/2509.17581), [repo](https://github.com/CroitoruAlin/PRNU-Bench)): 12,960 images from 126 sensors, about 100 each, all shot in one office from two sides. Only a "much smaller subset" is on Google Drive; the full set is promised after acceptance. Format and licence are not stated. One room is too narrow a range of content for detector training.
- **edltauSCI** ([Zenodo 17640511](https://zenodo.org/records/17640511), CC BY 4.0, 0.23 GB): 17 images per phone. Galaxy S24 and Redmi are JPEG; iPhone 13 Pro Max and 17 Pro are **HEIC**. Shot on default settings and copied by cable. Too small to matter.
- **PrnuModernDevices** ([readme](https://lesc.dinfo.unifi.it/PrnuModernDevices/README.txt), CC BY-SA 4.0, wget): 22 phones with anonymised folders C01–C22, each with 10 natural, 10 bokeh and 5 flat images. Models are not named.

### Sources set aside in the initial survey

These notes record the device coverage, file formats and access limits
observed during the initial search.

- **FODB** ([arXiv 2011.02241](https://arxiv.org/abs/2011.02241)): 27 phones, newest Pixel 3 and Moto G8 Plus. iPhones only up to the 8 Plus, Samsung up to the A6. 143 scenes per device, highest-quality JPEG. Published at `faui1-files.cs.fau.de/public/mmsec/datasets/fodb/`; the TLS chain was incomplete from here, so I could not open the page. Licence not verified.
- **Daxing** ([abstract via OpenAlex](https://api.openalex.org/works/doi:10.1109/ACCESS.2019.2928356), IEEE Access 2019): 43,400 images from 90 phones, 22 models, 5 brands, with the iPhone 6S (Plus) as the example model. It predates the iPhone 11. The IEEE PDF was blocked to me, so the model list and download link are unverified.
- **SOCRatES** ([site](https://socrates.eurecom.fr/), ICPRAM 2019): about 9,700 images from 103 student phones. Needs a signed licence, then a ZIP password by e-mail.
- **StegoAppDB** ([arXiv 1904.09360](https://arxiv.org/abs/1904.09360)): Pixel 1/2, S8, OnePlus 5, iPhone 6s–X. Shot with the custom Cameraw app, not the stock camera.
- **UNIFI HDR dataset** ([Sensors 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC6263505/)): phones up to the Mate 10 Pro and iPhone 8.
- **IMAGINE** ([SECRYPT 2023](https://www.scitepress.org/Papers/2023/121303/121303.pdf)): mostly DSLR and mirrorless cameras. The newest phones are the Galaxy A40 and Nokia 2.2. JPEGs unedited, fetched by wget.
- **SPAQ** ([CVPR 2020](https://ece.uwaterloo.ca/~z70wang/publications/cvpr20_smartphone.pdf), [repo](https://github.com/h4nwei/SPAQ)): phones up to about the Mi 6 and MIX 2. Downsampled to 512 px and stored as PNG. Baidu or Google Drive.
- **PIQ23** ([repo](https://github.com/DXOMARK-Research/PIQ2023)): portraits of people, request form, non-commercial use only.
- **SCIMD-6 / SCIMD-17** ([Zenodo 16663245](https://zenodo.org/records/16663245), [17317613](https://zenodo.org/records/17317613)): resized to 224×224, with no iPhones or Galaxy S models.
- **LAION-Mobile** ([arXiv 2609.11134](https://arxiv.org/abs/2609.11134)): taken from re-LAION web images; per the paper, current flagship phones are "essentially absent".
- **RealWorldBench** ([arXiv 2606.08634](https://arxiv.org/html/2606.08634)): includes iPhone 15, 15 Plus and 16 Pro and Galaxy S23, but only code is promised for release, not the photos.
- **RAISE** ([site](http://loki.disi.unitn.it/RAISE/)): RAW files from Nikon DSLRs, not phone JPEGs.
- **Dresden**: cameras from 2004 to 2009 (see [PRNU-Bench Table 1](https://arxiv.org/abs/2509.17581)).

### Not checked
Flickr originals (the API needs a key), Unsplash (originality not documented, [datasets repo](https://github.com/unsplash/datasets)), and review-site sample galleries (licences unknown).

## HEIC note
Apple lets the camera write JPEG only under **Settings › Camera › Formats › Most Compatible** ([Apple support 116944](https://support.apple.com/en-us/116944)). Otherwise new photos are HEIF, and transfer or sharing "might" convert them to JPEG. That "High Efficiency" is the factory default rests on press coverage of WWDC 2017 ([example](https://9to5mac.com/2017/06/08/ios-11s-new-heifhevc-camera-formats-will-save-you-50-on-storage/)). I could not open an Apple page that states the default.

A real iPhone user's JPEG is therefore often iOS's HEIC-to-JPEG export rather than a native capture. Both kinds deserve a place in the test set, but they should be labelled separately: CSAFE gives native JPEGs, and the FloreView iPhone 12 JPEG/HEIC pairs should carry a separate provenance label until their export path is established.

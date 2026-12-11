# Camera-original JPEG sources for steganalysis covers

This survey looks for full-size JPEGs written by dedicated cameras and available for research use. It considers capture provenance, signs of post-processing and access conditions. The November 10, 2026 search focused on bodies released from about 2015 to 2025 and prioritised sources that could be accessed without an account. The counts below describe that search.

Working files are in `cameras-src/`. The most useful one is `pb_counts.tsv`: one line per new Photography Blog review, with the observed full-size JPEG URLs. Eligibility remains subject to separate rights review.

## Sources assessed

| Survey priority | Source | Estimated candidate images | Technical access | Eligibility or rights limitation |
|---|---|---|---|---|
| 1 | Photography Blog review galleries | 13,412 from 258 more reviews, plus about 3,000 left in the 68 galleries already sampled | yes | robots.txt says `ai-train=no`; copyright notice forbids reproduction without permission |
| 2 | Wikimedia Commons "Taken with …" categories | 15% of 800 sampled files kept camera EXIF; the 54 categories checked hold about 295,000 files, not counting one mass upload. Expect several thousand usable after per-uploader caps | yes (API, compliant User-Agent) | most uploads of popular high-end bodies are Lightroom, Camera Raw or darktable exports |
| 3 | IMAGINE dataset (2023) | 1,219 from 41 Canon, Nikon, Sony and Fujifilm folders (bodies released 2015–2021) | yes (plain wget loop) | no data licence stated; server's TLS chain is incomplete; quality settings unknown until downloaded |
| ask first | Imaging Resource (Comparometer and review galleries) | about 3,000 lab shots from 149 cameras (2015–2023), and an estimated 16,000–30,000 gallery shots | technically yes, but the terms forbid automated access | obtain authorization from BGFG before automated retrieval |

Imaging Resource is the largest clean pool and the only source in this survey with explicit "Normal" JPEG shots among the sampled cameras. Its terms rule out a script unless BGFG agrees, so it sits outside the top three.

## Photography Blog

**What exists.** The reviews index ([photographyblog.com/reviews](https://www.photographyblog.com/reviews)) is drawn client-side from a search index. Rendered in a browser on 2026-11-10, its brand filter listed Canon 165, Nikon 171, Sony 149, Fujifilm 126, Panasonic 119, Olympus 80, Pentax 43, Leica 41, Ricoh 26 reviews, about 1,125 camera reviews in all, of which 251 are mirrorless, 109 DSLR and 645 compact. Paging by date gave 450 reviews published between January 2015 and February 2026; 327 of those were from dedicated-camera families counted in the survey. The count omitted phones, Instax, KeyMission and similar products. The survey's initial corpus used 64 reviews, leaving 263 to examine.

**File counts.** The survey checked 263 review pages (HTML only, 1.5 s apart) and counted the distinct "Download Original" JPEG links. One page returned 404 (`canon_eos_r_review`, probably a different slug), and four have no samples (Leica S3, Leica Q-P, Ricoh WG-60, Sony HX95). The remaining 258 reviews link **13,412 distinct full-size JPEGs**:

| Brand | JPEGs | Reviews |
|---|---|---|
| Canon | 2,659 | 57 |
| Nikon | 2,019 | 39 |
| Fujifilm | 2,012 | 38 |
| Panasonic | 1,950 | 35 |
| Sony | 1,934 | 34 |
| Olympus / OM System | 1,098 / 81 | 19 / 2 |
| Leica | 1,048 | 21 |
| Pentax | 363 | 6 |
| Ricoh | 248 | 7 |

By a slug-based guess, 7,791 come from interchangeable-lens bodies and 5,621 from compacts. By review year: 2015 3,054; 2016 2,306; 2017 2,018; 2018 1,817; 2019 1,727; 2020 962; 2021 383; 2022 113; 2023 277; 2024 92; 2025 353; 2026 310. No gallery had more than 99 files.

The models you already sample have more left. The earlier source lists (`camera-originals-500/sources.json` and `sources-extension.json`) record 4,024 sample links for 68 models, of which about 956 are in the corpus, so about 3,000 remain there.

**Are they camera output.** Each gallery opens with a sentence of the form "taken using the 45 megapixel Fine JPEG setting. The thumbnails below link to the full-sized versions, which have not been altered in any way" ([Canon EOS R5 review](https://www.photographyblog.com/reviews/canon_eos_r5_review)). Your earlier collection found two Photoshop-tagged files among about a thousand (`camera-originals-500/README.md`), so the claim mostly holds, but the EXIF Software check is still needed. Galleries include in-camera special modes (HDR, art filters, panoramas), and the "Preview Images" galleries (`photos/` path) can come from pre-production bodies; for the Canon EOS R5 the `photos/` and `sample_images/` copies of image 01 had the same size and Last-Modified, so they are duplicates there.

**JPEG quality.** The setting sentence named Fine in 142 reviews, SuperFine in 29, High in 11, Best in 8, Large in 6 and Extra Fine in 4; the rest give only the pixel count or have no such sentence. None named Normal, Standard or Basic. This source adds cameras, not a quality spread.

**URL pattern.** Review page: `https://www.photographyblog.com/reviews/<slug>_review`. Full-size files are the `href` of each `<a …>Download Original</a>` link, either `https://img.photographyblog.com/reviews/<slug>/sample_images/<slug>_NN.jpg` or, on some older reviews, `…/reviews/<slug>/photos/<slug>_NN.jpg`. Parse the links rather than guessing the path. RAW files sit beside them (`.cr3`, `.nef`, `.arw`, `.orf`, …); skip those.

**Terms.** [robots.txt](https://www.photographyblog.com/robots.txt) allows all paths for generic agents (only `/cpresources/`, `/vendor/`, `/.env`, `/cache/` are disallowed) and blocks a list of AI crawlers by name. It also carries Cloudflare content signals, `search=yes,ai-train=no,use=reference`, defines `ai-train` as "training or fine-tuning AI models", and calls these signals express reservations of rights under Article 4 of EU Directive 2019/790. [img.photographyblog.com/robots.txt](https://img.photographyblog.com/robots.txt) has the same signals. The [privacy page](https://www.photographyblog.com/page/privacy), section 10, says the site's content, images included, "cannot be reproduced without the express permission of the owners". I found no separate terms of use; the privacy page refers to "Terms of Service" without linking them. The site belongs to Photo 360 Ltd ([about](https://www.photographyblog.com/page/about)).

Training a CNN or other learned steganalysis detector on these photos plausibly counts as training an AI model under that signal. Using them as cover images to measure detectability of the program is a different use, but where the line falls is your legal call. If detectors will be trained on them, asking Photo 360 is the clean route.

## Wikimedia Commons

**Selecting by camera.** Commons has per-model categories named after the EXIF model, such as [Category:Taken with Pentax K-1](https://commons.wikimedia.org/wiki/Category:Taken_with_Pentax_K-1) or `Category:Taken with Sony ILCE-7M4`. The roots are under `Category:Photographs by camera manufacturer` (for example `Category:Photos taken with Canon`). Some guessed names have no category page: `Olympus OM-D E-M1 Mark II` (1 file), `Olympus E-M1MarkII`, `Olympus E-M5MarkII`, `Olympus E-M10MarkIII` and `Panasonic Lumix DC-TZ90`. Olympus names need looking up in the tree.

File counts from `prop=categoryinfo`, in two queries. The first, nine categories: Canon EOS R5 39,204; Ricoh GR III 12,657; Pentax K-1 11,843; Sony ILCE-7M4 7,297; Panasonic Lumix DC-G9 6,960; Nikon Z 8 2,226; OM System OM-1 1,048; Fujifilm X-T5 1,010; Leica Q2 228 (82,473 together). The second, 50 more names of which 45 have pages: Nikon Z 9 692,414 (almost certainly one mass upload); Nikon D3400 27,372; Canon EOS 5D Mark IV 22,555; Sony ILCE-6000 21,439; Nikon D7500 19,922; Nikon D750 16,094; Canon EOS 6D Mark II 13,859; Panasonic Lumix DC-GH5 12,030; Canon EOS M50 9,425; Canon EOS R6 Mark II 8,610; the rest from 0 (Nikon Z 6II) to 5,967 (Nikon D850). Without Nikon Z 9 the second query comes to 212,413 files, and both together to about 295,000. The second query's output is in `cameras-src/wm_catinfo.json`.

**How many are camera output.** I sampled 16 batches of 50 files through the API (metadata only) and kept those whose EXIF Software is empty or a firmware string (`Ver.02.00`, `ILCE-7M4 v1.05`, `Digital Camera X-T5 Ver4.21`, `PENTAX K-1 Ver. 1.40`) and that carry Make and Model. 117 of 800 passed. The rate depends on who uploaded: Canon EOS R5 0 of 150 across three points in time, Leica Q2 1 of 100, Ricoh GR III 1 of 100, Sony ILCE-7M4 3 of 100, Fujifilm X-T5 14 of 100, Nikon Z 8 23 of 100, OM System OM-1 7 of 50, Panasonic DC-G9 18 of 50, Pentax K-1 50 of 50. The rejected files are mostly Adobe Lightroom, Camera Raw, darktable, PaintShop Pro and jpg-Illuminator output. The Pentax K-1 category also held 14 files whose Software says `PENTAX K-3`, so check the EXIF Model rather than trust the category. Samples are in `cameras-src/wm_sample.tsv` and `wm_sample2.tsv`.

Because accepted files cluster by uploader, cap the number taken per uploader (`iiprop=user`) or the set will be a few people's holidays. JPEG quality varies with whatever the uploader's camera was set to; it has to be read from the quantisation tables after download.

**Unmodified originals.** I found no primary statement that MediaWiki stores uploads byte for byte; [Commons:Exif](https://commons.wikimedia.org/wiki/Commons:Exif) only says EXIF is shown and kept in `img_metadata`. The API returns each stored file's SHA-1 (`iiprop=sha1`), which a fetcher can verify. Whether a file is camera output has to be judged from its own EXIF and tables in any case.

**API query.** One request returns up to 50 files with metadata:

```
https://commons.wikimedia.org/w/api.php?action=query&format=json&formatversion=2
  &generator=categorymembers&gcmtitle=Category:Taken_with_Pentax_K-1&gcmtype=file&gcmlimit=50
  &prop=imageinfo&iiprop=url|size|mime|sha1|user|metadata&iimetadataversion=latest&maxlag=5
```

Continue with the returned `continue.gcmcontinue`. To sample by upload time, add `gcmsort=timestamp&gcmdir=asc&gcmstart=2023-06-01T00:00:00Z`. The original is `imageinfo[0].url` on `upload.wikimedia.org`, whose [robots.txt](https://upload.wikimedia.org/robots.txt) disallows only `/wikipedia/commons/archive/`.

**Rules for the script.**
- The [User-Agent policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy) requires a header naming the client with contact details (email, website or wiki user), in the form `<client>/<version> (<contact>) <library>/<version>`. It says not to copy a browser's agent; generic or missing agents may get HTTP 403.
- [Rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits) (page last edited 8 November 2026, described as new in 2026): 10 requests/minute for requests with nothing but an IP to identify them, 200/minute for unauthenticated bots with a compliant User-Agent. Limited requests get HTTP 429; respect `Retry-After`, otherwise wait at least 5 s or back off.
- The [robot policy](https://wikitech.wikimedia.org/wiki/Robot_policy) adds: Action API unauthenticated, concurrency 1 and under 5 requests/s; media from upload.wikimedia.org, total concurrency at most 2 and at most 25 Mbps over 10-second windows.

The earlier fetchers here sent `Mozilla/5.0 (research dataset download)`, a browser-style agent without contact. That falls into the 10-requests-per-minute tier and probably explains the 429 saved in `research/raw/s1.json`. Something like `MnemoCodeResearchFetcher/1.0 (https://github.com/hobby-eng; <your email>) python-urllib/3` should get the 200/minute tier. I used that form with the GitHub address for my 16 sample requests.

At 50 files per request, scanning the 295,000 files above takes about 5,900 requests, about 30 minutes at 200 per minute.

**Licence.** Every file carries a free licence or public-domain status chosen by the uploader; attribution and share-alike terms vary per file and come from the file page.

## IMAGINE dataset

[IMAGINE](https://kisi.pcz.pl/imagine/) (Bernacki and Scherer, SECRYPT 2023, [paper](https://www.scitepress.org/Papers/2023/121303/121303.pdf), DOI 10.5220/0012130300003555) is a camera-identification benchmark. The paper says "The dataset contains JPG images coming directly from cameras – they are not edited in any software in any way" and that all cameras were "set to their default shooting mode with default white balance" (p. 801). Its Table 2 lists release years and resolutions per device.

Counts disagree slightly: the web page says 2,816 images of 60 cameras, the paper 2,489 images of 55 devices, and the [bash download script](https://kisi.pcz.pl/imagine/download/bash_imagine_download_script.sh) has 67 folders totalling 2,486 files. Of those, 41 folders from Canon, Nikon, Sony and Fujifilm bodies released 2015 or later hold **1,219 files**: Canon 651 (EOS 1D X II, 5D IV, 6D II, 90D, 750D ×2, 760D ×2, M3 ×2, M5 ×2, M50 ×2, M100, M200, R, R5, R6, RP, PowerShot G9 X II ×2), Nikon 415 (D5, D6, D500, D780, D850, D5600 ×2, D7200 ×2, Z6 ×2, Z6 II, Z7, Z7 II), Sony 135 (A1, A7R III, A9, RX100 VI), Fujifilm 18 (X-T200). Older bodies (D3100, D610, D750, D810, P100, SX270 HS, A7S) and phones, drones and the action camera make up the rest. Folder pairs such as `Canon_EOS_750D_0` and `_1` are two physical copies of one model.

URL pattern: `https://kisi.pcz.pl/imagine/img/<Folder>/<n>.jpg` with `n` from 1 to the count in the script; some folders use `.JPG`. No login or form. The page credits the Polish review site Optyczne.pl for part of the images.

The page and paper state no data licence; the site footer reads "Copyright © Częstochowa University of Technology". The paper itself is CC BY-NC-ND 4.0, which covers the paper, not the images. Cite the paper if you use the set.

The server sends an incomplete certificate chain: curl stops with "unable to get local issuer certificate" and WebFetch with "unable to verify the first certificate". A browser fetches the missing intermediate itself. The script should add that intermediate CA to its trust bundle rather than switch verification off.

"Default shooting mode" may give lower JPEG settings. Nikon's manual for the Coolpix P1100 lists "Normal (default setting)", compression about 1:8 ([manual](https://onlinemanual.nikonimglib.com/p1100/en/08-03.html)). I did not verify the defaults of the Nikon DSLRs and mirrorless bodies in IMAGINE, nor Canon's or Sony's. The quality has to be measured from the downloaded files.

## Imaging Resource

The site was rebuilt on WordPress and now belongs to BGFG ("Copyright © 2026 BGFG"). The old pages and files are still served.

**Comparometer (lab shots).** The tool at [compare-images](https://www.imaging-resource.com/compare-images/) reads a static [index.json](https://www.imaging-resource.com/wp-content/uploads/comparometer/index.json) of 1,251 cameras, 184 flagged current, and one record per camera (for example [cams/2933.json](https://www.imaging-resource.com/wp-content/uploads/comparometer/cams/2933.json) for the Sony A7 IV). Each shot entry has the full-size path and the camera's EXIF, including the `Quality` setting. Of the 175 camera models selected for the survey, 149 have shots dated 2015 or later, with 3,016 full-size JPEGs (Canon 728, Sony 570, Panasonic 505, Nikon 424, Fujifilm 388, Olympus 195, Pentax 117, Ricoh 36, Leica 31, OM System 22). The newest is the Panasonic S5 II, shot in February 2023. Scenes are the lab set (still life, outdoor and indoor portraits, posters, resolution chart, viewfinder shots, multi-target), shot at each ISO, so scene variety is low.

Quality values in the records: Fine 61 cameras, Extra Fine 21, FINE 17, Best 7, SP FINE 5 (GFX), Superfine 4, Normal 3. The Normal shots come from the **Canon EOS M100** and **PowerShot G1 X Mark III** (both "Fine; Normal") and the Sony HX300 (released in 2013). These were the documented examples of lower-quality camera JPEGs in the records examined.

Full-size path: `https://media.imaging-resource.com/legacy/PRODS/<slug>/FULLRES/<shot>.JPG` (the `www` path answers 301 to it). Per-camera data is in `cameras-src/ir_counts.tsv`.

**Review galleries (real-world shots).** The [camera review sitemap](https://www.imaging-resource.com/review-cameras-sitemap.xml) and its eight continuations list 692 gallery pages across all years. Each gallery figure caption gives file name, byte size and pixel size; files ending `-MOD` are edited versions (for example a 4579×5724 crop of a 7008×4672 frame) and must be skipped. Counts of unedited JPEGs in seven galleries: Sony A7 IV 383 (plus 98 `-MOD`), Olympus E-M1 II 477, Fujifilm X-T3 216, Panasonic G9 109, Canon G7 X II 94, Nikon Z50 73, Pentax KP 73. With about 150 cameras in the survey with reviews from 2015 to 2023, that suggests 16,000 (at the median) to 30,000 (at the mean) gallery JPEGs; this is an extrapolation from seven galleries.

Gallery page: `https://www.imaging-resource.com/cameras/<review-slug>/gallery/`. Full-size file: `https://old.imaging-resource.com/PRODS/<slug>/FULLRES/<name>.JPG` (the `www` path answers 302 there; the `media.` host returns 404 for gallery files).

**Terms.** The image pages are permissive. The new site says "Unretouched straight-from-camera image … you may download them for personal evaluation" ([example](https://www.imaging-resource.com/PRODS/canon-r5/canon-r5GALLERY.HTM)); old pages say "Visitors to this site may download images for local, private, non-commercial use" ([example](https://old.imaging-resource.com/PRODS/sony-a7-iv/Y-JG-A7-IV-FE-24-105-1358.HTM)). The [Terms of Use](https://www.imaging-resource.com/terms-of-use/) (last updated 30 September 2025), section 7, allow "a single copy for your personal, non-commercial use" and prohibit to "scrape, crawl or use automated means to access or copy the Site". [robots.txt](https://www.imaging-resource.com/robots.txt) (comment dated 17 October 2026) disallows only search paths for generic agents; [old.imaging-resource.com/robots.txt](https://old.imaging-resource.com/robots.txt) disallows a few unrelated paths. The terms decide: a script needs BGFG's permission.

The dated access probe retrieved only robots.txt, nine sitemap files, several pages and 175 Comparometer JSON records (about 2 MB, one per second). No images were downloaded. The seven gallery counts were recorded from the rendered pages.

## DPReview

The galleries are still online after the 2023 sale to Gear Patrol. The [listing](https://www.dpreview.com/sample-galleries/) runs to 97 pages of about 20 galleries (cameras, lenses and phones together, about 1,900 galleries). Image files live under `https://www.dpreview.com/wp-content/uploads/sample_galleries/L-<gallery id>/<n>.jpg`. With `?w=1800` the server resizes (454,362 bytes for one EOS M100 sample); without the query it returned 8,865,017 bytes, which looks like the original upload. Galleries mix camera JPEGs with Raw conversions (some file names carry `.acr` or `.c1`).

The automated survey received HTTP 403 challenge pages for gallery pages, `wp-json`, the sitemap, robots.txt and the terms. The survey examined the rendered listing and terms separately. The [Terms of Use](https://www.dpreview.com/terms-of-use/) (Gear Patrol LLC, last updated 29 May 2026), section 6, prohibit using "automated means, including scrapers, crawlers, bots, scripts" without prior written consent. Ruled out.

## Camera makers' own sample pages

None is a practical source.

- **Canon Japan.** [EOS R6 Mark II samples](https://personal.canon.jp/product/camera/eos/r6mk2/image-sample) are 1000×666 and described as resized for web display. I found no Canon Global, Europe or USA page with full-size downloads.
- **Nikon Japan.** The [Z8 page](https://www.nikon-image.com/products/mirrorless/lineup/z_8/sample.html) (redirects to nij.nikon.com) links 139 KB images. Older pages such as the [D850](https://www.nikon-image.com/products/slr/lineup/d850/sample.html) still offer 18–24 MB originals, about ten per model, but state the samples were shot with pre-production units (in the sample page's description) and that RAW shots were converted to JPEG. The Z 6II and D7500 pages offer only small files.
- **Fujifilm.** The [X-T5 gallery](https://www.fujifilm-x.com/global/products/cameras/x-t5/gallery/) has six images at 3000×2000 (the X-T5 is 40 MP), 1.3–3.9 MB.
- **Sony.** The [α7R IV photo gallery](https://sony.co.jp/en/Products/di_photo-gallery/camera/ILCE-7RM4) serves "extralarge" files of about 1.5 MB for a 61 MP camera, so they are resized, and some are Pixel Shift composites.
- **Ricoh Imaging.** The [GR III/GR IIIx works page](https://www.ricoh-imaging.co.jp/english/products/gr-3/ex/) links 11 full-size files (6000×4000, 12–14 MB stated). Genuine, but about ten per model. I did not read Ricoh's terms.
- **OM System, Leica, Panasonic.** Searches found no official full-size download pages. OM System's [OM-1 Mark II feature page](https://explore.omsystem.com/c/en/om-1-mark-ii-revealing-wonder) and Leica's [Q3 page](https://leica-camera.com/en-US/q3) did not show any in search results; I did not open them. This is unverified rather than proven absent.

## Flickr

Every API method needs an application key: `api_key` is a required argument of [flickr.photos.search](https://www.flickr.com/services/api/flickr.photos.search.html), and the [key page](https://www.flickr.com/services/api/misc.api_keys.html) says "To use the Flickr API you need to have an application key", obtained through an online application describing the use. I did not open the application form, so I cannot confirm whether it requires a signed-in Flickr account. [robots.txt](https://www.flickr.com/robots.txt) ends with `User-agent: *` / `Disallow: /`, so the API is the only sanctioned route.

Search has no camera or EXIF filter and returns "at most the first 4,000 results" per query; `license` takes Creative Commons licence ids and `extras` can return `url_o` and `original_format`. Per the [URL docs](https://www.flickr.com/services/api/misc.urls.html), "original files are the exact file uploaded to Flickr", available only when the owner allows; the provider documents the original-file URL pattern. The [API terms](https://www.flickr.com/services/api/tos/) allow non-commercial use and say not to cache or store photos "other than for reasonable periods". Licences are per photo. Camera originals would have to be found by text or group search and filtered with `flickr.photos.getExif`, one call per photo. Possible, but it needs a key and slow filtering.

## Other dataset leads

- **Dresden Image Database.** Published at ACM SAC 2010 ([DOI 10.1145/1774088.1774427](https://doi.org/10.1145/1774088.1774427)), so every body predates 2010. The IMAGINE paper describes it as containing "mostly charge-coupled" (CCD) devices. The ACM page answered 403 and the project host timed out, so I could not read the device list.
- **RAISE.** [8,156 RAW images](http://loki.disi.unitn.it/RAISE/) from three cameras; the [download page](http://loki.disi.unitn.it/RAISE/download.html) lists Nikon D40, D90 and D7000. The survey sought camera-written JPEGs.
- **Warwick Image Forensics Dataset** ([arXiv 2004.10469](https://arxiv.org/abs/2004.10469v2)): over 58,600 images from 14 cameras with varied exposure settings, released free for forensic use. The abstract names neither the models, the formats nor a download location. Unverified; worth a look at the full paper if more dedicated-camera files are needed.
- VISION, FloreView, CSAFE and ForensiCam-215K, already on disk or read, are phones only.

## Further leads, not checked in depth

- **Neocamera** ([X-T5 samples](https://www.neocamera.com/camera/fuji/xt5/samples)) is described in search results as offering unmodified full-resolution samples at the highest JPEG quality. The server refused connections on 2026-11-10 (curl timeout, WebFetch ECONNREFUSED).
- **Optyczne.pl** contributed part of IMAGINE. Its [robots.txt](https://www.optyczne.pl/robots.txt) disallows `/test/`, `/lib/`, `/ads/` and shop pages only. I did not find its sample-image pages or terms.
- **Fotopolis.pl** has camera tests with "Zdjęcia przykładowe do pobrania" (sample photos to download), for example the [Nikon D7500 test](https://www.fotopolis.pl/testy/aparaty/28980-nikon-d7500-test-aparatu/strona/10). Not opened.
- **Impress Digital Camera Watch** keeps full-size `_o.jpg` files for review galleries on `asset.watch.impress.co.jp` ([example](https://dc.watch.impress.co.jp/img/dcw/docs/1609/045/html/09_o.jpg.html)); its [robots.txt](https://dc.watch.impress.co.jp/robots.txt) restricts only Googlebot from image pages. I did not read its terms ([guide](https://www.watch.impress.co.jp/guide/)), and galleries mix product shots with samples.

## JPEG quality spread

The sources examined yielded few camera-original JPEGs at lower quality settings. Photography Blog reported Fine or better in the reviewed galleries. Imaging Resource documented Normal shots for the two Canon models in the sampled release window and for the earlier Sony HX300. IMAGINE, shot in default modes, may include Normal from the Nikon bodies, but that is unverified. Commons varies with each uploader. For all sources the quality has to be estimated from the quantisation tables after download.

## Not verified

- Whether Commons stores uploads byte for byte.
- Whether Flickr's key application requires a signed-in account.
- IMAGINE's data licence and the JPEG settings its cameras used.
- The size of Imaging Resource's galleries beyond the seven counted.
- Official full-size samples from OM System, Leica and Panasonic.
- Neocamera's terms and contents (site unreachable).
- The Dresden device list (paper behind a 403).
- The Warwick dataset's formats and access.

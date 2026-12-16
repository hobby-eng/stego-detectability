# JPEG input manifests and rights

[Protocol 3.9](../PROTOCOL.md#5-photos) lists 29,271 candidate paths in four
manifests. The counts precede download, decoding, eligibility, exposure
exclusion, scene grouping and assignment. They do not give the size of a
training or confirmation cohort.

| Manifest | Candidate rows | Recorded input identity |
| --- | ---: | --- |
| [Base roster](../server/photos.jsonl) | 18,685 | Per-file SHA-256 or member CRC-32 and ZIP location |
| [IMAGINE](../server/photos-imagine.jsonl) | 1,219 | First-download SHA-256 receipt |
| [Wikimedia Commons](../server/photos-wikimedia.jsonl) | 1,215 | Per-file SHA-1 |
| [Flickr](../server/photos-flickr.jsonl) | 8,152 | SHA-256 of a locally held original where pinned; otherwise first-download SHA-256 receipt |

The [source roster](../server/source-roster.json) binds the four input lists
by SHA-256. The verifier checks the list bytes and combined digest. A
first-download receipt identifies the bytes retrieved for that run.
Capture provenance and eligibility require separate evidence. For Flickr,
the fetcher refuses a file without the listed width and height or without
EXIF camera tags (Flickr has served reduced copies in place of originals), originals held locally are
pinned by [`flickr_originals.py`](../server/flickr_originals.py) and copied to
the server instead of downloaded, and the census checks image dimensions against EXIF and rejects missing,
excluded or unreviewed camera identities and detected editing marks.
Capture provenance still depends on the accuracy of the source metadata.
[Prelaunch audit](../audits/0.1.0.md#aud-011)

The census records device grouping, quantization, dimensions, editing indicators
and exclusions. Where a dataset has no physical unit identifier, the device
group can be the camera make and model. Use the realized census and scene
inventory for cohort counts. Keep the [exposure register](../server/exposed.json)
with the dataset identity for any replay.

## Source conditions

A download URL or an input-list flag records an operational input, not a
license. The historical roster includes sources with unresolved reuse
conditions. The note in `source-roster.json` retains the path used when its
digest was recorded. The study's code notice now lives in [LICENSING.md](../LICENSING.md).
The active roster sets `external_control` to `deferred` pending rights review. The prior approval flag remains in the [historical audit](../audits/0.1.0.md#aud-011).
Resolve the corpus terms and attribution for the intended use before running
or distributing data, derivatives or trained artifacts. The code license
does not grant rights in the photographs, metadata or benchmark corpora.

Use the [CSAFE data record](https://figshare.com/articles/dataset/CSAFE_Multi-camera_Smartphone_Image_Database/26932084)
for CSAFE attribution and the individual source records for Commons and Flickr.
The [BOWS2 archive description](https://dud.inf.tu-dresden.de/~westfeld/rsp/)
describes the distribution context. Keep license and attribution evidence
alongside per-file identities in a run record. See the
[third-party notice](../LICENSING.md) for the code
distinction.

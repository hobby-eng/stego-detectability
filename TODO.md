# Open tasks

## JPEG study 0.1.0

### Review the Flickr camera identities (AUD-020-FUN014)

The census admits a Flickr photo only when its camera identity (EXIF make and model) has a row in
[`camera-identities.tsv`](studies/jpeg/server/camera-identities.tsv). The table reviews the identities of
the originals held so far. 811 of the 2,059 identities of the frozen Flickr list
([`photos-flickr.jsonl`](studies/jpeg/server/photos-flickr.jsonl)) have no row, so the census excludes
their 2,569 rows (31.5 %) as `unreviewed-camera-identity`, whatever original is obtained for them later.

To do, on the computer that holds the Flickr originals:

1. List the identities without a row (run from the repository root):

   ```bash
   python3 -I - <<'EOF'
   import csv, json
   def clean(t): return " ".join(str(t).replace("\x00", " ").split()).casefold()
   with open("studies/jpeg/server/camera-identities.tsv") as stream:
       known = {(clean(r["make"]), clean(r["model"])) for r in csv.DictReader(stream, delimiter="\t")}
   with open("studies/jpeg/server/photos-flickr.jsonl") as stream:
       rows = [json.loads(line) for line in stream if line.strip()]
   seen = {}
   for r in rows:
       seen.setdefault((clean(r.get("make", "")), clean(r.get("model", ""))), []).append(r)
   missing = sorted(k for k in seen if k not in known)
   print(len(missing), "identities without a row")
   for key in missing:
       first = seen[key][0]
       print(f"{first.get('make', '')}\t{first.get('model', '')}\t{len(seen[key])} rows, e.g. {first['path']}")
   EOF
   ```

2. Review each one as the existing rows were reviewed, against the originals: add a row with the make
   and model as EXIF gives them and, for a camera, its canonical make and model; otherwise leave those
   empty and give the reason `non-camera-identity` or `unresolved-camera-identity`.
3. Run the command again: it must report 0 identities without a row. Commit the table.

AUD-020-FUN014 stays open until the table covers every identity of the list.

### Thresholds of the external control's high-load criterion (AUD-021-DOC002)

Section 10 of the protocol asks that both networks "reliably catch the high-load case" (J-UNIWARD at 0.4
bits per non-zero AC). The amendments of 18 December 2026 set provisional values: a test P_E of at most
0.20 at quality 75 and at most 0.35 at quality 95, for each network (`RELIABLE_PE` in
[`control.py`](studies/jpeg/server/control.py)).

Open question: which thresholds to set. One value for both qualities is poorly calibrated: the published
SRNet error is 0.067 at quality 75 and 0.176 at quality 95, so a value that is loose at 75 catches only a
gross fault there, and one that is strict at 95 can fail a correct pipeline. Dropping the clause and
reporting the high-load P_E descriptively is the alternative.

To do before the external control is activated: get an independent assessment of the thresholds from
Codex, decide them, and fix them in the protocol and in `control.py`.

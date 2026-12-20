"""Convolutional ranking of the screening candidates (protocol 3.3, section 4.4); also the GPU pilot.

One network B (train.py; three channels with --color) is trained once on a mixture of the screening
windows (screen.py features) of all mode-1 candidates at load 0.05 from the screening training
devices; the epoch is chosen on a tenth of the training devices (at least one, by hash). The assessment devices
(base.is_assessment) then score each candidate's map windows on the photos every candidate wrote (the
common photos of the CPU assessment, WORK/screen/summary.json), windows without changes included as
in the DCTR assessment: the share caught at 5 % false alarms, with the threshold from that candidate's
clean windows, and P_E. Writes OUT/cnn_ranking.json for
`screen.py assess --cnn-ranking`, the score of every assessment pair in OUT/scores/NAME.npz (for the
figures), and OUT/pilot.json (minutes per epoch, pairs per second, peak GPU
memory, batch) for the cost estimate of the main stage.

  python3 -I screen_cnn.py --work /workspace/real-stego/screening --variants screen-variants.json \
      --out /workspace/real-stego/screening/cnn --pretrained --color --clean-negatives [--batch-pairs N]

Synthetic messages only; nothing here reads or writes a secret.
"""
import argparse
import gzip
import hashlib
import json
import os
import sys

import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import is_assessment, pair_metrics  # noqa: E402
from logs import read_csv, read_json  # noqa: E402
from train import Pairs, add_training_args, fit, load_negatives, load_rows, scores_of, window_hashes  # noqa: E402

LOAD = 0.05
VALIDATION_SHARE = 10  # a tenth of the training devices chooses the epoch


def validation_devices(devices):
    """A tenth of `devices`, at least one: the first by hash."""
    ordered = sorted(set(devices), key=lambda d: hashlib.sha256(f"screen-cnn|{d}".encode()).hexdigest())
    return set(ordered[:max(1, len(ordered) // VALIDATION_SHARE)])


def fitting_rows(work, names, profiles, color):
    # Intersect estimated positives per photo. Random positives are optional at each common photo.
    rows = load_rows(work, names, {"estimated", "random"}, set(), color=color)
    common = set.intersection(*({r["path"] for r in rows if r["variant"] == name and r["kind"] == "estimated"}
                                for name in names))
    by_profile = {}
    for name in names:
        by_profile.setdefault(profiles[name], []).append(name)
    groups = {name: {} for name in names}
    for row in rows:
        if row["path"] in common and not is_assessment(row["device"]):
            groups[row["variant"]].setdefault(row["path"], {})[row["kind"]] = row
    # A profile with sigma alternatives contributes one pair per photo and window kind.
    # Rotate among its settings in a stable, shuffled order.
    fitting = []
    for variants in by_profile.values():
        for i, path in enumerate(sorted(common, key=lambda path: hashlib.sha256(path.encode()).digest())):
            candidates = variants[i % len(variants):] + variants[:i % len(variants)]
            if path not in groups[candidates[0]]:
                continue
            fitting.append(groups[candidates[0]][path]["estimated"])
            for name in candidates:
                random = groups[name][path].get("random")
                if random is not None:
                    fitting.append(random)
                    break
    return fitting


def main():
    ap = argparse.ArgumentParser()
    add_training_args(ap)
    ap.add_argument("--variants", required=True, help="screen-variants.json; several files comma-separated")
    a = ap.parse_args()
    variants = [v for f in a.variants.split(",") for v in read_json(f)]
    names = [v["name"] for v in variants
             if v["mode"] == 1 and v["model"] == "juniward" and v["load"] == LOAD and "null_of" not in v and "sweep_of" not in v]
    for name in names:
        if not os.path.isfile(os.path.join(a.work, "windows", f"{name}.csv")):
            sys.exit(f"{name}: missing required screening window index")
    if not names:
        sys.exit(f"no screening windows of mode-1 variants at load {LOAD} in {a.work}/windows")
    profiles = {v["name"]: v.get("sigma_of") or v["profile"] for v in variants if v["name"] in names}
    from seal import digest_of

    indexes = {name: digest_of(os.path.join(a.work, "windows", f"{name}.csv")) for name in names}
    fitting = fitting_rows(a.work, names, profiles, a.color)
    held = validation_devices(r["device"] for r in fitting)
    train = [r for r in fitting if r["device"] not in held]
    val = [r for r in fitting if r["device"] in held]
    negatives = [r for r in load_negatives(a.work, names, set())
                 if not is_assessment(r["device"]) and r["device"] not in held] if a.clean_negatives else []
    if a.limit:
        train, val, negatives = train[: a.limit], val[: a.limit], negatives[: a.limit]
    if not train or not val:
        sys.exit(f"not enough pairs: {len(train)} train, {len(val)} validation")
    arrays = window_hashes(a.work, train + val + negatives, a.color, a.sca)
    model, result, d, device, amp, chunks = fit(a, train, val, negatives)
    # The exact training lists and the checkpoints' receipt, as train.py keeps them (AUD-009-BLD002).
    def manifest(part):
        return sorted(f"{r['variant']}|{r.get('base', '')}|{r['key']}|{r['path']}" for r in part)
    recipe = {k: v for k, v in sorted(vars(a).items()) if k not in ("work", "out", "workers", "threads", "max_minutes")}
    with gzip.GzipFile(os.path.join(a.out, "inputs.json.gz.part"), "wb", mtime=0) as listed:
        listed.write(json.dumps(dict(train=manifest(train), negatives=manifest(negatives), validation=manifest(val),
                                     recipe=recipe, window_sha256=arrays), sort_keys=True).encode())
    os.replace(os.path.join(a.out, "inputs.json.gz.part"), os.path.join(a.out, "inputs.json.gz"))
    summary = read_json(os.path.join(a.work, "screen", "summary.json"))
    common = set(summary["common_paths"][f"juniward {LOAD}"])
    census = read_csv(os.path.join(a.work, "..", "census.csv"))
    expected = {r["path"] for r in census if r["path"] in common and is_assessment(r["device"])}
    ranking = {}
    for name in names:
        by_path = {}
        for r in read_csv(os.path.join(a.work, "windows", f"{name}.csv")):
            if r["kind"] == "estimated" and r["path"] in common and is_assessment(r["device"]):
                r["variant"] = name
                if r["path"] in by_path and r != by_path[r["path"]]:
                    sys.exit(f"{name}: conflicting assessment rows for {r['path']}")
                by_path[r["path"]] = r
        if by_path.keys() != expected:
            sys.exit(f"{name}: assessment windows differ from the common assessment cohort")
        part = [by_path[path] for path in sorted(by_path)]
        if not part:
            continue
        window_hashes(a.work, part, a.color, a.sca)
        loader = torch.utils.data.DataLoader(Pairs(a.work, part, a.sca, a.color), batch_size=a.batch_pairs,
                                             num_workers=a.workers)
        cs, ss, order = scores_of(model, loader, d, device, amp, a.sca, a.color, chunks)
        os.makedirs(os.path.join(a.out, "scores"), exist_ok=True)
        dest = os.path.join(a.out, "scores", f"{name}.npz")
        np.savez(dest + ".part.npz", cover=np.asarray(cs), stego=np.asarray(ss),
                 path=np.array([part[i]["path"] for i in order]), device=np.array([part[i]["device"] for i in order]))
        os.replace(dest + ".part.npz", dest)
        ranking[name] = pair_metrics(cs, ss, [part[i]["device"] for i in order], 0.05)
        pe = ranking[name]["pe"]
        print(f"{name}: caught at 5 % {ranking[name]['caught5']:.3f}, P_E {pe:.3f} on {len(part)} pairs", flush=True)
    # Every candidate needs its scores: a ranking with one missing would let the screening choose on
    # DCTR alone, as if the network had ranked it.
    missing = sorted(set(names) - set(ranking))
    if missing:
        sys.exit(f"no assessment windows to score for {missing}: the network ranking is not complete")
    history = result["history"]
    minutes = result["elapsed_seconds"] / 60
    pilot = dict(model=a.model, color=a.color, batch_pairs=a.batch_pairs, chunks=chunks,
                 epochs=len(history), minutes=minutes,
                 minutes_per_epoch=round(minutes / max(1, len(history)), 2),
                 train_pairs_per_second=round(result["processed_pairs"] / max(1e-9, minutes * 60), 2),
                 peak_gb=max((h["peak_gb"] or 0) for h in history) if history else None,
                 device=torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu")
    # The pilot first and the ranking last, each whole: the ranking marks the run complete, so an
    # interrupted run never leaves a ranking without its pilot (AUD-004-BLD006).
    if not history or minutes <= 0 or pilot["train_pairs_per_second"] <= 0:
        sys.exit(f"the pilot measured nothing ({len(history)} epochs, {minutes} minutes): not complete")
    for name, value in (("pilot.json", pilot), ("cnn_ranking.json", dict(load=LOAD, candidates=names, ranking=ranking,
                                                                     window_indexes=indexes,
                                                                     training={k: result[k] for k in result if k != "args"}))):
        with open(os.path.join(a.out, name + ".part"), "w") as f:
            json.dump(value, f, indent=1)
        os.replace(os.path.join(a.out, name + ".part"), os.path.join(a.out, name))
    files = ("best.pt", "last.pt", "inputs.json.gz", "pilot.json", "cnn_ranking.json",
             *(f"scores/{name}.npz" for name in names))
    with open(os.path.join(a.out, "checkpoints.sha256.part"), "w") as receipt:
        for name in files:
            with open(os.path.join(a.out, name), "rb") as stream:
                print(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {name}", file=receipt)
    os.replace(os.path.join(a.out, "checkpoints.sha256.part"), os.path.join(a.out, "checkpoints.sha256"))
    print(json.dumps(pilot), flush=True)


if __name__ == "__main__":
    main()

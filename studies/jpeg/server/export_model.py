"""Exports a trained judge for StegoCode (protocol 3.9, section 0): model.onnx, detector.json (input
preparation, window grid, pooling, the frozen threshold, scope, hashes) and, with --fixtures, the window
scores of public photos that an implementation in the app must reproduce.

  python3 -I export_model.py --run runs/RUN --out DIR [--work RESULTS --family F --judge B --load L] [--fixtures a.jpg]
  (--fixtures needs --work, whose census names the held-out test photos a fixture must not be)
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time

import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import luma_qt, representatives  # noqa: E402
from common import SIDE  # noqa: E402
from score_grid import Judge, chroma_reader, corners, pooled, score_recipe  # noqa: E402
from windows import chroma_steps  # noqa: E402
from logs import read_json, read_rows, read_text  # noqa: E402

FORMAT = "stegocode-detector/1"
PREPARATION = dict(
    version="idct64-1",
    window="64 x 64 blocks (512 x 512 pixels) of the luminance plane",
    grid="window starts every 64 blocks from 0 along each side, plus one window ending at the last whole block when "
         "the side is not a multiple of 64 blocks; a side under 64 blocks is not scored (score_grid.grid)",
    luminance="each 8 x 8 block: exact inverse DCT of (coefficient x quantisation step), no rounding or clipping, / 64",
    chroma="Cb and Cr the same way on their own grid, each sample repeated to the luminance size, cut to the window; "
           "zeros for a grey photo",
    layout="N x C x 512 x 512 float32, channels Y (and Cb, Cr when the input has 3 channels)",
    output="two logits; the score is softmax(logits)[1], the share of stego")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def frozen(work, family, judge, load, band):
    """Pooling, threshold and scope that admit.py froze for this judge and load, for all photos (band
    None) or one quality band decided on its own; every recorded confirmation of that scope, keyed."""
    dev = read_json(os.path.join(work, "admit-dev.json"))
    pool = ((dev.get("pooling") or {}).get(f"{family}|{judge}") or {}).get("pool")
    fams = dev.get("families", {}) if band is None else ((dev.get("band_results") or {}).get(band) or {}).get("families", {})
    rung = next((r for r in (fams.get(family) or {}).get("rungs", []) if r["load"] == load), None)
    rec = (rung or {}).get("judges", {}).get(judge) or {}
    out = dict(model=rec.get("model"), scope="all photos" if band is None else f"JPEG quality band {band}",
               pooling=pool, threshold=rec.get("threshold"), comparison="score > threshold", false_alarm=0.01,
               measured_on="clean photos of half B, one per scene",
               development=dict(status=(rung or {}).get("status"), tpr=rec.get("tpr"), fpr=rec.get("fpr"),
                                excess=rec.get("excess"), statistical_upper=rec.get("upper"), decision_bound=rec.get("bound"), devices=rec.get("devices"),
                                stego_photos=rec.get("stego_photos"), clean_photos=rec.get("clean_photos")))
    path = os.path.join(work, "admit-confirm.json")
    if os.path.exists(path):
        # Keyed by the decision's own key ("MODE|all bands" or "MODE|BAND"), never merged (AUD-009-API002).
        wanted = "all bands" if band is None else band
        out["confirmation"] = {key: dict(proposed=d.get("proposed"), admitted=d.get("admitted"),
                                         steps=[s.get("status") for s in d.get("steps", [])])
                               for key, d in sorted((read_json(path).get("decisions") or {}).items())
                               if d.get("winner") == family and key.split("|", 1)[-1] == wanted}
    return out


def bound_to(work, run, best):
    """Why the frozen threshold belongs to these checkpoint bytes, or why it does not (AUD-009-API001):
    the scores it was set on name this best.pt, and so does the seal when the run is in it."""
    name = os.path.basename(os.path.normpath(run))
    receipt = os.path.join(work, "scores", name + ".jsonl.model")
    if not os.path.exists(receipt) or read_text(receipt).strip() != best:
        return f"the scores of {name} were made by another checkpoint than this best.pt"
    seal = os.path.join(work, "dev-seal.json")
    if not os.path.exists(seal):
        return "no development seal: the threshold is not frozen"
    sealed_input = read_json(seal)
    if sealed_input.get("rehearsal_relaxed"):
        return "rehearsals cannot authorize calibrated export"
    files = sealed_input.get("files") or {}
    from seal import check, development_rows

    problems, _, _ = check(work)
    if problems:
        return "; ".join(problems)

    score_path = f"scores/{name}.jsonl"
    if sealed_input.get("scores", {}).get(score_path) != development_rows(os.path.join(work, score_path), allow_test=True):
        return "the calibration scores differ from the development seal"
    for entry in ("census.csv", "scenes.json", "photo-digests.json"):
        if not os.path.exists(os.path.join(work, entry)) or files.get(entry) != sha256(os.path.join(work, entry)):
            return f"the seal does not identify {entry}"
    if files.get("admit-dev.json") != sha256(os.path.join(work, "admit-dev.json")):
        return "admit-dev.json, the source of the threshold, is not the sealed one"
    recipe_path = score_path + ".recipe"
    recipe_file = os.path.join(work, recipe_path)
    if (files.get(recipe_path) is None or not os.path.isfile(recipe_file)
            or files[recipe_path] != sha256(recipe_file)
            or read_text(recipe_file).strip() != score_recipe(
                run, os.path.join(work, "census.csv"), os.path.join(work, "scenes.json"))):
        return "the scoring implementation or environment differs from the frozen recipe"
    sealed = files.get(f"runs/{name}/best.pt")
    if sealed != best:
        return f"the development seal names another best.pt for {name}"
    conf = os.path.join(work, "admit-confirm.json")
    if os.path.exists(conf) and read_json(conf).get("seal") != sha256(seal):
        return "admit-confirm.json was made for another development seal"
    return None


def held_out_photos(work):
    """{path: SHA-256} of the census's test photos (the digest from photo-digests.json, None without it)."""
    from base import part_of

    digests = read_json(os.path.join(work, "photo-digests.json")) if os.path.isfile(os.path.join(work, "photo-digests.json")) else {}
    return {r["path"]: digests.get(r["path"]) for r in read_rows(os.path.join(work, "census.csv"))
            if part_of(r["split"], r["device"]) == "test"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="a train.py output folder (results.json, best.pt)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="", help="the result folder with admit-dev.json")
    ap.add_argument("--family", default="")
    ap.add_argument("--judge", default="", help="B or C")
    ap.add_argument("--load", default="")
    ap.add_argument("--band", default="", help="a quality band decided on its own; all photos when empty")
    ap.add_argument("--uncalibrated", action="store_true", help="export the network without a threshold")
    ap.add_argument("--fixtures", default="", help="comma-separated public JPEG files")
    ap.add_argument("--photos", default="", help="folder the fixture paths are relative to")
    ap.add_argument("--opset", type=int, default=17)
    ap.add_argument("--weights-license", help="reviewed licence record covering the training start and derived weights")
    a = ap.parse_args()
    a.fixtures = a.fixtures.split(",") if a.fixtures else []
    if len({os.path.basename(name) for name in a.fixtures}) != len(a.fixtures):
        ap.error("public fixture filenames must be unique")
    # A fixture is checked against the study's held-out test photos, calibrated export or not: without the
    # result folder there is nothing to check it against (AUD-020-FUN010).
    if a.fixtures and not a.work:
        ap.error("--fixtures requires --work, the result folder whose census names the held-out test photos")
    result = read_json(os.path.join(a.run, "results.json"))
    args = result["args"]
    best = sha256(os.path.join(a.run, "best.pt"))
    decision = None
    if not a.uncalibrated:
        if not a.work or not a.photos or not a.weights_license or not a.fixtures:
            ap.error("calibrated export requires --work, --photos, public --fixtures and a reviewed --weights-license record")
        if not os.path.isfile(a.weights_license) or not os.path.getsize(a.weights_license):
            ap.error("the weights licence record must be a readable, nonempty file")
        decision = frozen(a.work, a.family, a.judge, a.load, a.band or None)
        # The threshold belongs to the network admission chose for this rung, and to its exact bytes.
        if os.path.realpath(a.run) != os.path.realpath(os.path.join(a.work, "runs", decision["model"] or "")):
            sys.exit("calibrated export requires the sealed run directory")
        if decision["model"] != os.path.basename(os.path.normpath(a.run)):
            sys.exit(f"admission scored judge {a.judge} at load {a.load} with {decision['model']}, not with {a.run}")
        problem = bound_to(a.work, a.run, best)
        if problem:
            sys.exit(f"no calibrated export: {problem}")
    # Everything is made in a staging folder and published only when it is whole and checked (AUD-009-API003).
    final, out = a.out.rstrip("/"), f"{a.out.rstrip('/')}.part-{os.getpid()}"
    if os.path.lexists(final):
        sys.exit("export exists; choose a new output directory")
    os.makedirs(out)
    a.out = out
    try:
        export(a, result, args, best, decision, final, out)
    finally:
        shutil.rmtree(out, ignore_errors=True)  # gone already when the export was published


def export(a, result, args, best, decision, final, out):
    """Builds the export in `out` and publishes it as `final` only when it is whole and checked."""
    judge = Judge(a.run, batch=4, device="cpu")
    judge.model.float().eval()
    channels = 3 if judge.color else 1
    onnx_path = os.path.join(a.out, "model.onnx")
    dummy = torch.zeros(1, channels, SIDE * 8, SIDE * 8)
    torch.onnx.export(judge.model, dummy, onnx_path + ".part", input_names=["windows"], output_names=["logits"],
                      dynamic_axes={"windows": {0: "n"}, "logits": {0: "n"}}, opset_version=a.opset, dynamo=False)
    os.replace(onnx_path + ".part", onnx_path)
    import onnxruntime as ort

    session = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])

    def both(x):
        """The scores of PyTorch and of ONNX Runtime, one window at a time (a full-resolution stem needs
        about a gigabyte per window)."""
        ts, os_ = [], []
        for one in x.split(1):
            with torch.no_grad():
                ts.append(torch.softmax(judge.model(one), 1)[:, 1].numpy())
            logits = session.run(None, {"windows": one.numpy()})[0]
            e = np.exp(logits - logits.max(1, keepdims=True))
            os_.append(e[:, 1] / e.sum(1))
        return np.concatenate(ts), np.concatenate(os_)

    rng = np.random.default_rng(5)
    probe = torch.from_numpy(rng.normal(0, 30, (2, channels, SIDE * 8, SIDE * 8)).astype(np.float32))
    started = time.time()
    t, o = both(probe)
    seconds = (time.time() - started) / 2
    worst = float(np.abs(t - o).max())
    finite = bool(np.isfinite(t).all() and np.isfinite(o).all())  # NaN never counts as agreement
    if decision is not None:
        import jpeglib

        from admit import MIN_B_DEVICES, MIN_B_PHOTOS
        from logs import score_rows

        cohort = representatives(os.path.join(a.work, "census.csv"), os.path.join(a.work, "scenes.json"))["B"]
        scores = os.path.join(a.work, "scores", decision["model"] + ".jsonl")
        calibration = {r["path"]: r[decision["pooling"]] for r in score_rows(scores)
                       if r["part"] == "B" and r["variant"] == "original" and r["path"] in cohort}
        if len(calibration) < MIN_B_PHOTOS or len({cohort[p]["device"] for p in calibration}) < MIN_B_DEVICES:
            raise ValueError("sealed calibration support is below the study minimum")
        hashes = read_json(os.path.join(a.work, "photo-digests.json"))
        b_scores = []
        for name in sorted(calibration):
            photo = os.path.join(a.photos, name)
            if sha256(photo) != hashes[name]:
                raise ValueError(f"calibration photo differs from the verified corpus: {name}")
            jpeg = jpeglib.read_dct(photo)
            steps = chroma_steps(jpeg)
            places = corners(jpeg.height // 8, jpeg.width // 8, steps)
            if not places:
                raise ValueError(f"missing calibration windows: {name}")
            x = judge.inputs(jpeg.Y, luma_qt(jpeg), chroma_reader(jpeg, steps), places)
            cpu, exported = both(x)
            worst = max(worst, float(np.abs(cpu - exported).max()))
            finite = finite and bool(np.isfinite(cpu).all() and np.isfinite(exported).all())
            b_scores.append(pooled(exported)[decision["pooling"]])
        threshold = decision["threshold"]
        disagreed = sum((exported > threshold) != (calibration[name] > threshold)
                        for name, exported in zip(sorted(calibration), b_scores, strict=True))
        if disagreed:
            raise ValueError(f"ONNX changes {disagreed} of {len(b_scores)} sealed B decisions at the frozen threshold")
        decision["calibration"] = dict(runtime="ONNX Runtime CPU FP32", photos=len(b_scores),
                                       disagreements=disagreed)
    fixtures = []
    if a.fixtures:
        import jpeglib

        # A fixture is a public JPEG: a held-out test photo of this study, named by its path or carrying
        # its bytes, is refused (AUD-020-FUN010).
        held = held_out_photos(a.work)
        for name in a.fixtures:
            path = os.path.join(a.photos, name) if a.photos else name
            if name in held or (held and os.path.isfile(path) and sha256(path) in held.values()):
                sys.exit(f"{name} is a held-out test photo of this study, not a public fixture: nothing exported")
        for name in a.fixtures:
            path = os.path.join(a.photos, name) if a.photos else name
            jpeg = jpeglib.read_dct(path)
            y, qt, steps = jpeg.Y.astype(np.int16), luma_qt(jpeg), chroma_steps(jpeg)
            places = corners(jpeg.height // 8, jpeg.width // 8, steps)
            if not places:
                continue
            x = judge.inputs(y, qt, chroma_reader(jpeg, steps), places)
            t, o = both(x)
            worst = max(worst, float(np.abs(t - o).max()))
            finite = finite and bool(np.isfinite(t).all() and np.isfinite(o).all())
            fixtures.append(dict(file=os.path.basename(name), sha256=sha256(path), size=[jpeg.height, jpeg.width],
                                 windows=[list(p) for p in places], torch=[float(v) for v in t], onnx=[float(v) for v in o],
                                 pooled_torch=pooled(t), pooled_onnx=pooled(o)))
    if decision is not None and not fixtures:
        raise ValueError("calibrated export requires at least one scoreable public JPEG fixture")
    if not finite or not np.isfinite(worst) or worst > 1e-4:
        shutil.rmtree(out, ignore_errors=True)
        sys.exit(f"ONNX Runtime and PyTorch disagree or give non-finite scores (largest difference {worst}): nothing exported")
    start = result.get("start") or {}
    licence = None
    if a.weights_license:
        record = os.path.join(a.out, "WEIGHTS-LICENSE.txt")
        shutil.copyfile(a.weights_license, record)
        licence = dict(file=os.path.basename(record), sha256=sha256(record))
    spec = dict(format=FORMAT, network=dict(file="model.onnx", sha256=sha256(onnx_path), opset=a.opset,
                                             architecture=args["model"], input_channels=channels,
                                             stem_stride=args.get("stem_stride", 1), precision="float32"),
                preparation=PREPARATION,
                pooling_rules=dict(max="largest window score", mean="mean of the window scores",
                                   top5="mean of the five largest window scores"),
                decision=decision,
                scope=dict(family=a.family, judge=a.judge, load=a.load, band=a.band or "all photos",
                           note="photos like the evaluated population (protocol section 9.4 and the final report's scope); "
                                "a check against this detector only, not a probability that a photo is safe"),
                provenance=dict(run=os.path.basename(os.path.normpath(a.run)), best_pt_sha256=best,
                                results_sha256=sha256(os.path.join(a.run, "results.json")),
                                training_identity=result.get("training_identity"), start=start,
                                init_chain=result.get("init_chain"),
                                torch=torch.__version__, onnxruntime=ort.__version__),
                weights_source=dict(source=start.get("source"), tag=start.get("tag"), licence_record=licence),
                parity=dict(max_abs_score_difference=worst, cpu_seconds_per_window=round(seconds, 3),
                            note="A calibrated export preserves the sealed threshold and checks decisions on B."))
    with open(os.path.join(a.out, "detector.json"), "w") as f:
        json.dump(spec, f, indent=1)
    if fixtures:
        with open(os.path.join(a.out, "fixtures.json"), "w") as f:
            json.dump(dict(preparation=PREPARATION["version"], network_sha256=spec["network"]["sha256"], photos=fixtures), f, indent=1)
    size = round(os.path.getsize(onnx_path) / 2**20, 1)
    if os.path.lexists(final):
        raise FileExistsError(final)
    os.replace(out, final)
    print(json.dumps(dict(out=final, onnx_mb=size, max_abs_score_difference=worst,
                          cpu_seconds_per_window=round(seconds, 3), fixtures=len(fixtures))), flush=True)


if __name__ == "__main__":
    main()

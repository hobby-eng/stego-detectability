"""Verify the frozen scientific photo inventory before download and reuse."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import shutil
import subprocess
import uuid
import zlib
from pathlib import Path

MANIFESTS = ("photos.jsonl", "photos-imagine.jsonl", "photos-wikimedia.jsonl", "photos-flickr.jsonl")
# The locks a stage takes on its work folder (watch.sh, lock_work): a folder that holds only them is new.
def stage_lock(name):
    """A lock file of the stages (watch.sh, lock_work): $WORK/.stage.lock and its stage and member locks."""
    return name.startswith(".stage") and name.endswith(".lock")
ROOT = Path(__file__).resolve().parent
# python3 -I leaves this folder out of the import path. It comes after the interpreter's own folders, so
# that a module beside this one never stands in for an installed one, such as torch (AUD-020-BLD001).
sys.path.append(str(ROOT))


def verified_manifest(root=ROOT):
    record = (root / "source-roster.json").read_bytes()
    policy = json.loads(record)
    if set(policy["files"]) != set(MANIFESTS):
        raise ValueError("unexpected roster file inventory")
    combined = bytearray()
    for name in MANIFESTS:
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != policy["files"][name]:
            raise ValueError(f"{name} differs from the reviewed source roster")
        combined.extend(data)
    if hashlib.sha256(combined).hexdigest() != policy["combined_sha256"]:
        raise ValueError("combined roster digest mismatch")
    # Every caller gets canonical paths: a reviewed list with a climbing path is still refused
    # (AUD-020-SEC006).
    check_paths(combined)
    return hashlib.sha256(record).hexdigest(), combined


def check_paths(payload):
    """Every photo path of the lists is relative, canonical (no `.`, `..`, empty or backslash part) and
    listed once: `p.jpg` and `./p.jpg` would name one file under two keys of the assignment."""
    seen = set()
    for line in payload.splitlines():
        if not line.strip():
            continue
        path = json.loads(line)["path"]
        if (not isinstance(path, str) or path.startswith("/") or "\\" in path
                or any(part in ("", ".", "..") for part in path.split("/"))):
            raise ValueError(f"photo path {path!r} is not a canonical relative path")
        if path in seen:
            raise ValueError(f"photo path {path!r} is listed twice")
        seen.add(path)


def check_work(work, signature, initialize):
    # Use a unique temporary file and publish by link without replacing another
    # process's identity. Helpers may start at the same time as the coordinator.
    mark = work / "source-roster.sha256"
    if not mark.exists() and initialize:
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=work, prefix=".roster-", delete=False) as f:
            tmp = Path(f.name)
            f.write(f"{signature}\n{uuid.uuid4().hex}\n".encode())
        try:
            if any(not p.name.startswith(".roster-") and not stage_lock(p.name) and p != mark
                   for p in work.iterdir()) and not mark.exists():
                raise ValueError("previous work has no source roster identity; use a fresh work directory")
            try:
                os.link(tmp, mark)
            except FileExistsError:
                pass
        finally:
            tmp.unlink()
    identity = mark.read_text().splitlines() if mark.is_file() else []
    if len(identity) != 2 or identity[0] != signature or len(identity[1]) != 32:
        raise ValueError("work directory does not match this source roster")


def require_external_control():
    policy = json.loads((ROOT / "source-roster.json").read_bytes())
    if policy.get("external_control") != "approved":
        raise ValueError("external control corpus not approved in source-roster.json; see protocol section 10")


def first_download_sets():
    # Sources whose lists carry no digest (IMAGINE): their bytes are fixed by the photo receipt at the
    # first download, and checked against it from then on.
    return set(json.loads((ROOT / "source-roster.json").read_bytes()).get("first_download_sets", []))


def checked_photo(row, path, first_download=frozenset(), decode=True, dest=None, checks=None):
    """The SHA-256 of a listed photo whose bytes are the row's; with `decode`, a photo that passes the
    fetcher's acceptance too (accept_photo), whatever its source (AUD-023-FUN002)."""
    sha = hashlib.sha256()
    sha1 = hashlib.sha1() if row.get("sha1") else None
    crc = 0
    count = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            count += len(chunk)
            sha.update(chunk)
            if sha1 is not None:
                sha1.update(chunk)
            if row.get("crc") is not None:
                crc = zlib.crc32(chunk, crc)
    digest = sha.hexdigest()
    if not (row.get("sha1") or row.get("sha256") or row.get("crc") is not None) and row.get("set") not in first_download:
        raise ValueError(f"unbound photo identity: {path}")
    if ((row.get("bytes") is not None and row["bytes"] != count)
            or (row.get("sha256") and row["sha256"] != digest)
            or (sha1 is not None and row["sha1"] != sha1.hexdigest())
            or (row.get("crc") is not None and row["crc"] != crc)):
        raise ValueError(f"photo differs from the source inventory: {path}")
    if row.get("set") in first_download and not (row.get("sha1") or row.get("sha256") or row.get("crc") is not None):
        from fetch_photos import download_receipt_holds

        if not download_receipt_holds(row, path, digest):
            raise ValueError(f"first-download provenance missing or changed: {path}")
    if decode:
        from fetch_photos import accept_photo

        try:
            accept_photo(row, path, dest, set() if checks is None else checks, digest)
        except RuntimeError as error:
            raise ValueError(f"the photo is not accepted: {path}: {error}") from error
    return digest


def reported_failures(photos, payload):
    """The photos of this list that the last fetch could not provide (fetch-report.json): their files, where they
    have one, are no input, as with a decoder that gave no answer (AUD-023-FUN003). Empty without a report."""
    try:
        report = json.loads((photos / "fetch-report.json").read_bytes())
    except FileNotFoundError:
        return set()
    if report["roster_sha256"] != hashlib.sha256(payload).hexdigest():
        return set()
    return {failure["path"] for failure in report["failures"]}


def check_photos(work, photos, payload, create):
    receipt = work / "photo-digests.json"
    previous = json.loads(receipt.read_bytes()) if receipt.exists() else None
    if previous is None and any((work / name).exists() for name in ("scenes.json", "census.csv")):
        raise ValueError("existing scene or census inputs require their original photo receipt")
    if previous is None and not create:
        raise ValueError("CPU photo verification receipt missing")
    used = []
    current = {}
    first_download = first_download_sets()
    if previous is None:
        from fetch_photos import checks_of

        checks, failed = checks_of(photos), reported_failures(photos, payload)
    else:
        checks, failed = set(), set()
    for raw in payload.splitlines(keepends=True):
        row = json.loads(raw)
        name = row["path"]
        if previous is not None and name not in previous:
            continue
        path = photos / name
        if previous is None and not path.exists():
            continue
        if name in failed:
            print(f"left out, as the fetch reported it failed: {name}", file=sys.stderr)
            continue
        current[name] = checked_photo(row, path, first_download, decode=previous is None, dest=photos, checks=checks)
        used.append(raw)
    if not current:
        raise ValueError("no listed photo is present: nothing to take a receipt of")
    if previous is not None and current != previous:
        raise ValueError("photo bytes differ from the CPU census inputs")
    if create:
        tmp = work / "photos-used.jsonl.part"
        tmp.write_bytes(b"".join(used))
        tmp.replace(work / "photos-used.jsonl")
        if previous is None:
            tmp = receipt.with_suffix(".part")
            tmp.write_text(json.dumps(current, sort_keys=True) + "\n")
            tmp.replace(receipt)


def gpu_uuid(value):
    try:
        if isinstance(value, bytes) and len(value) == 16:
            parsed = uuid.UUID(bytes=value)
        else:
            parsed = uuid.UUID(str(value).removeprefix("GPU-").removeprefix("MIG-"))
        return str(parsed) if parsed.int else None
    except (ValueError, TypeError):
        return None


def cuda_slots(cuda, mask, allow_cpu=False):
    """Give each worker a selector in the parent process's CUDA visibility order."""
    count = cuda.device_count()
    if not count:
        if allow_cpu:
            return ["cpu"]
        raise ValueError("no CUDA device is visible to PyTorch")
    if mask is None:
        return [str(i) for i in range(count)]
    selectors = mask.split(",")
    if len(selectors) != count or len(set(selectors)) != count or any(not s.strip() for s in selectors):
        raise ValueError("CUDA_VISIBLE_DEVICES does not map one-to-one to the devices visible to PyTorch")
    return selectors


def probe_cuda():
    import torch

    slots = cuda_slots(torch.cuda, os.environ.get("CUDA_VISIBLE_DEVICES"), os.environ.get("ALLOW_CPU") == "1")
    if slots != ["cpu"]:
        for index in range(len(slots)):
            value = torch.ones(1, device=f"cuda:{index}", dtype=torch.float32).add_(1).item()
            if value != 2:
                raise ValueError(f"CUDA device {index} failed its FP32 preflight")
    print(" ".join(slots))


def pilot_hardware():
    probe = shutil.which("nvidia-smi")
    if probe:
        try:
            identity = subprocess.check_output(
                [probe, "--query-gpu=uuid,name,driver_version", "--format=csv,noheader"],
                timeout=15, text=True, stderr=subprocess.DEVNULL).strip()
            ids = [gpu_uuid(row.partition(",")[0].strip()) for row in identity.splitlines()]
            if ids and all(ids) and len(ids) == len(set(ids)):
                return identity
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        import torch
        if not torch.cuda.is_available():
            return "cpu"
        devices = [torch.cuda.get_device_properties(i) for i in range(torch.cuda.device_count())]
        ids = [gpu_uuid(getattr(d, "uuid", None)) for d in devices]
        if ids and all(ids) and len(ids) == len(set(ids)):
            return [str(torch.version.cuda), list(zip(ids, (d.name for d in devices)))]
    except (ImportError, OSError, RuntimeError):
        pass
    # Setup can install PyTorch. Until the device can be identified, do not reuse its speed measurement.
    return "unidentified-" + uuid.uuid4().hex


def stage_recipe(script, work):
    """Hash input bytes and scientific settings before reusing a completed stage."""
    files = {p.name: p for pat in ("*.py", "*.sh", "*.json") for p in ROOT.glob(pat)}
    wheelhouse = os.environ.get("PYTHON_WHEELHOUSE")
    if wheelhouse:
        lock = Path(wheelhouse) / "requirements.lock"
        if not lock.is_file():
            raise ValueError("the configured wheelhouse has no requirements.lock")
        files["python-lock"] = lock
    if weights := os.environ.get("STEGO_IMAGENET_WEIGHTS"):
        files["imagenet-weights"] = Path(weights)
    files["pack-identity"] = ROOT / "PACK-IDENTITY"
    files["stage-script"] = script
    files["source-roster-instance"] = work / "source-roster.sha256"
    stage = script.name
    if stage in ("gpu_stage.sh", "confirm_stage.sh"):
        for name in ("families.json", "variants.json"):
            path = work / name
            files["effective-" + name] = path if path.exists() else ROOT / name
        for name in ("census.csv", "scenes.json", "photo-digests.json", "screening/cnn/pilot.json"):
            files[name] = work / name
        files["initial-weights"] = ROOT / "weights/jin_srnet.ckpt"
    if stage == "confirm_stage.sh":
        files["seal"] = work / "dev-seal.json"
    if stage == "screen_gpu.sh":
        files["census"] = work / "census.csv"
        summary = work / "screening/screen/summary.json"
        if summary.is_file():
            # Reranking rewrites the report. Only the comparison cohort enters the fit.
            common = json.loads(summary.read_bytes())["common_paths"].get("juniward 0.05", [])
        else:
            common = []
        windows = work / "screening/windows"
        for pattern in ("*.csv", "tiles/**/*.npy", "codes/**/*.npy", "codes/**/*.npz"):
            for path in windows.glob(pattern):
                files["window:" + str(path.relative_to(windows))] = path
        hardware = pilot_hardware()
        quota = Path("/sys/fs/cgroup/cpu.max")
        resources = [hardware, len(os.sched_getaffinity(0)), quota.read_text().strip() if quota.exists() else None]
    names = ("STAGE CONTROL SHARD BATCH FAMILIES STAGE_EPOCHS RUNG_EPOCHS CNN_EPOCHS CNN_MINUTES "
             "RUN_HOURS ALLOW_CPU ALLOW_PARTIAL CONTROL_DIR PHOTOS TRAIN_PHOTOS SEED OPEN_TEST "
             "PART STEGO_IMAGENET_SHA256 DCTR_JUDGES SCORE_BATCH DCTR_PLAN_SUBSPACE ALLOW_SMALL_B B_MODEL C_MODEL STC DCTR_TRAIN_PHOTOS SCREEN_MIN_PHOTOS CNN_EPOCHS B_EPOCHS TRAIN_ARGS").split()
    if stage == "cpu_stage.sh":
        # A census-only run (cpu_stage.sh, STOP_AFTER_CENSUS=1) is a run of its own; the setting means nothing
        # to the other stages, whose recipe it must not change.
        names.append("STOP_AFTER_CENSUS")
    names.extend(k for k in os.environ if k.startswith("REHEARSAL_"))
    inputs = {}
    for name, path in sorted(files.items()):
        if path.exists():
            with path.open("rb") as stream:
                inputs[name] = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            inputs[name] = None
    pinned_lock = os.getenv("STAGE_PYTHON_LOCK_SHA256")
    if pinned_lock and inputs.get("python-lock") != pinned_lock:
        raise ValueError("the wheel lock changed during stage identity verification")
    recipe = [inputs, {k: os.getenv(k) for k in sorted(names)}]
    if stage == "screen_gpu.sh":
        recipe.extend((sorted(common), resources, os.getenv("WORKERS"), os.getenv("CUDA_VISIBLE_DEVICES")))
    return hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuda-slots", action="store_true", help="probe the visible CUDA devices and print worker selectors")
    ap.add_argument("--work", type=Path)
    ap.add_argument("--stage-recipe", type=Path)
    ap.add_argument("--initialize", action="store_true")
    ap.add_argument("--output", type=Path)
    ap.add_argument("--external-control", action="store_true")
    ap.add_argument("--photos", type=Path)
    ap.add_argument("--create-receipt", action="store_true")
    a = ap.parse_args()
    if a.cuda_slots:
        probe_cuda()
        return
    if (a.photos and not a.work) or (a.create_receipt and not a.photos):
        ap.error("--photos requires --work; --create-receipt requires --photos")
    if a.stage_recipe and not a.work:
        ap.error("--stage-recipe requires --work")
    if a.external_control:
        require_external_control()
    signature, payload = verified_manifest()
    if a.work:
        check_work(a.work, signature, a.initialize)
    if a.stage_recipe:
        print(stage_recipe(a.stage_recipe, a.work))
    if a.photos:
        check_photos(a.work, a.photos, payload, a.create_receipt)
    if a.output:
        with tempfile.NamedTemporaryFile(dir=a.output.parent, prefix=".photo-list-", delete=False) as f:
            tmp = Path(f.name)
            f.write(payload)
        try:
            tmp.replace(a.output)
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, ImportError, RuntimeError) as error:
        raise SystemExit(f"Source roster check failed: {error}")

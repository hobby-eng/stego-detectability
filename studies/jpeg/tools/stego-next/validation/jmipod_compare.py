"""Compare independent J-MiPOD against an external public numerical oracle.

Run with the hash-pinned oracle environment. Reference source is never read.
The supervisor admits bounded image jobs and samples whole-machine memory
every five seconds. Generated fixtures, maps and results stay in target.

The campaign's identity binds the probe binary to the sources Cargo built it
from (its dep-info file): a probe older than any of them is refused, and a
resumed campaign must list exactly the same sources with the same digests.
Each case has an attempt limit and a wall-clock limit; a case that exceeds
either is recorded as failed with its reason.
"""

import argparse
import ast
import hashlib
import fcntl
from contextlib import contextmanager
import importlib.metadata
import json
import os
import signal
from pathlib import Path
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "target/jmipod-comparison"
DEFAULT_PROBE = ROOT / "target/release/examples/jmipod_probe"
# A case stopped for resource recovery starts again at most this often in all.
DEFAULT_ATTEMPTS = 3
# Wall-clock seconds of one attempt of a case, its probe runs included.
DEFAULT_CASE_SECONDS = 4 * 3600
# Files the campaign depends on besides the probe's own sources.
CAMPAIGN_FILES = ("Cargo.toml", "Cargo.lock", "validation/public-cases.json",
                  "validation/requirements-jmipod.txt")
FI_SCALE = 20.0  # TIFS Eq. (27) normalizes the oracle's integer kernel by 20.
RATES = (0.05, 0.4)
LEGACY_CONTROLLER = (
    "e18566fca995f12e095c808aa6f52737f7992adb00cfea6bf7e776a879603d28"
)
LEGACY_CALCULATION = (
    "e0dc79a58a4ab35a0a09edb23fc844077bedc7915658a4db12db201b98ef8bfe"
)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("MemTotal:", "MemAvailable:")):
            name, value, _unit = line.split()
            values[name[:-1]] = int(value) * 1024
    counters = Path("/proc/vmstat").read_text().splitlines()
    swaps = dict(line.split() for line in counters)
    swap_pages = int(swaps["pswpin"]) + int(swaps["pswpout"])
    values["SwapBytes"] = swap_pages * os.sysconf("SC_PAGE_SIZE")
    full = Path("/proc/pressure/memory").read_text().splitlines()[1]
    values["MemoryFullAvg10"] = float(full.split()[1].split("=")[1])
    return values


def durable_directory(path):
    if path.is_dir():
        return
    durable_directory(path.parent)
    path.mkdir(exist_ok=True)
    sync_parent(path)


def sync_parent(path):
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def durable_output(path, mode, encoding=None):
    temporary = path.with_name(path.name + ".pending")
    with temporary.open(mode, encoding=encoding) as stream:
        yield stream
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    sync_parent(path)


def write_json(path, value):
    with durable_output(path, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2, allow_nan=False) + "\n")


def fixture(path, coefficients, quant):
    import numpy as np
    with durable_output(path, "wb") as stream:
        stream.write(struct.pack(
            "<QQ", coefficients.shape[1], coefficients.shape[0],
        ))
        stream.write(np.asarray(quant, dtype="<u2").tobytes())
        stream.write(np.asarray(coefficients, dtype="<i2").tobytes())


def function_contract(names):
    tree = ast.parse(Path(__file__).read_text())
    nodes = [ast.dump(node, include_attributes=False)
             for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    constants = [ast.dump(node, include_attributes=False)
                 for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name)
                         and target.id in {"FI_SCALE", "RATES"}
                         for target in node.targets)]
    encoded = json.dumps(nodes + constants, sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def calculation_contract():
    return function_contract({
        "compare_rate", "differences", "ternary_entropy",
    })


def checkpoint_contract():
    return function_contract({
        "fixture", "differences", "ternary_entropy", "compare_rate",
        "worker", "load_information", "save_information", "load_result",
        "cache_context", "valid_information", "write_json", "sync_parent",
        "durable_output", "durable_directory", "oracle_versions", "sha256",
    })


def oracle_versions():
    return {name: importlib.metadata.version(name)
            for name in ("conseal", "jpeglib", "numpy", "scipy")}


def cache_context(fixture_digest, case, positions, rate=None, payload=None,
                  probe=DEFAULT_PROBE):
    context = {
        "schema": 1, "fixture_sha256": fixture_digest,
        "public_image_sha256": case["sha256"], "positions": positions,
        "oracle_versions": oracle_versions(),
        "reference_api": "conseal.jmipod.compute_cost",
    }
    if rate is not None:
        context.update({
            "calculation_contract": calculation_contract(),
            "driver_sha256": sha256(probe),
            "policy": "Both including DC", "rate": rate,
            "payload_bits": payload,
        })
    return context


def valid_information(values, shape):
    import numpy as np
    if values.shape != shape or values.dtype != np.dtype("float64"):
        return False
    flat = values.reshape(-1)
    for start in range(0, flat.size, 131072):
        chunk = flat[start:start + 131072]
        if not np.all(np.isfinite(chunk)) or np.any(chunk <= 0):
            return False
    return True


def load_information(path, context, shape):
    import numpy as np
    metadata = path.with_suffix(".meta.json")
    if not path.exists() or not metadata.exists():
        return None
    try:
        recorded = json.loads(metadata.read_text())
        if recorded.get("context") != context:
            return None
        if sha256(path) != recorded.get("sha256"):
            return None
        values = np.load(path, mmap_mode="r", allow_pickle=False)
        return values if valid_information(values, shape) else None
    except (FileNotFoundError, ValueError, EOFError):
        return None


def save_information(path, values, context):
    import numpy as np
    with durable_output(path, "wb") as stream:
        np.save(stream, values, allow_pickle=False)
    write_json(path.with_suffix(".meta.json"), {
        "context": context, "sha256": sha256(path),
    })


def load_result(path, context, legacy_digest=None):
    if not path.exists():
        return None
    try:
        digest = sha256(path)
        row = json.loads(path.read_text())
        metadata_path = path.with_suffix(".meta.json")
        if metadata_path.exists():
            recorded = json.loads(metadata_path.read_text())
            if (recorded.get("context") == context
                    and recorded.get("sha256") == digest):
                return row
        if (legacy_digest is None or digest != legacy_digest
                or context["calculation_contract"] != LEGACY_CALCULATION
                or row["rate_bpnzac"] != context["rate"]
                or row["payload_bits"] != context["payload_bits"]
                or row["rust"]["positions"] != context["positions"]):
            return None
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return None
    # Sync failures must propagate, rather than turning into a cache miss.
    write_json(metadata_path, {
        "context": context, "sha256": digest,
        "producer_controller_sha256": LEGACY_CONTROLLER,
        "recovery": "Retained metric under an unchanged calculation",
    })
    return row


def differences(actual, expected):
    import numpy as np
    valid = (expected > 0) & np.isfinite(expected)
    if not np.all(valid):
        raise ValueError("reference beta is zero or non-finite; inspect it")
    relative = np.abs(actual / expected - 1)
    return {
        "median_relative": float(np.median(relative)),
        "p99_relative": float(np.quantile(relative, 0.99)),
        "max_relative": float(np.max(relative)),
        "correlation": float(
            np.corrcoef(actual.ravel(), expected.ravel())[0, 1]
        ),
    }


def ternary_entropy(beta):
    import numpy as np
    valid = beta > 0
    b = beta[valid]
    values = -2 * b * np.log(b) - (1 - 2 * b) * np.log1p(-2 * b)
    return float(np.sum(values / np.log(2)))


def compare_rate(
    coefficients, quant, information, nonzero_ac, rate, fixture_path, output,
    probe=DEFAULT_PROBE, seconds=DEFAULT_CASE_SECONDS,
):
    import conseal
    import numpy as np
    payload = rate * nonzero_ac
    started = time.perf_counter()
    (plus, minus), reported_payload = conseal.jmipod.probability(
        coefficients, quant, rate, n=nonzero_ac
    )
    reference_seconds = time.perf_counter() - started
    if not np.array_equal(plus, minus):
        raise ValueError("the oracle did not produce symmetric probabilities")
    beta_path = output / f"beta-{rate}.bin"
    completed = subprocess.run(
        [str(probe), str(fixture_path), "0", repr(payload),
         str(beta_path), "all"],
        check=True, capture_output=True, text=True, timeout=seconds,
    )
    measurement = json.loads(completed.stdout)
    if measurement["quantity"] != "beta":
        raise ValueError("the driver returned the wrong numerical quantity")
    beta = np.fromfile(beta_path, dtype="<f8").reshape(coefficients.shape)
    all_metrics = differences(beta, plus)
    ac = np.ones(beta.shape, dtype=bool)
    ac[:, :, 0, 0] = False
    ac_metrics = differences(beta[ac], plus[ac])
    usable = (plus > 1e-250) & (plus < 0.32) & np.isfinite(information)
    implied = (
        information[usable] / FI_SCALE * plus[usable]
        / np.log2((1 - 2 * plus[usable]) / plus[usable])
    )
    inferred_lambda = float(np.median(implied))
    achieved = ternary_entropy(beta)
    result = {
        "rate_bpnzac": rate, "payload_bits": payload,
        "reference_reported_payload_bits": float(reported_payload),
        "reference_entropy_bits": ternary_entropy(plus),
        "rust_entropy_bits": achieved,
        "all_coefficients": all_metrics, "ac_coefficients": ac_metrics,
        "lambda_reference_inferred_normalized": inferred_lambda,
        "lambda_reference_p1": float(np.quantile(implied, 0.01)),
        "lambda_reference_p99": float(np.quantile(implied, 0.99)),
        "lambda_relative": abs(measurement["lambda"] / inferred_lambda - 1),
        "reference_seconds": reference_seconds, "rust": measurement,
        "rust_beta_sha256": sha256(beta_path),
    }
    result["passes"] = (
        all_metrics["median_relative"] < 1e-3
        and all_metrics["p99_relative"] < 5e-2
        and abs(achieved-payload) <= max(1, 1e-6*payload)
    )
    write_json(output / f"result-{rate}.json", result)
    # Retain the fixture, numerical summary and output digest.
    beta_path.unlink()
    return result


def worker(args, manifest):
    import conseal
    import jpeglib
    import numpy as np
    case = manifest["cases"][args.worker]
    public_root = Path(manifest["public_root"]).resolve()
    image_path = (public_root / case["path"]).resolve()
    if (not image_path.is_relative_to(public_root)
            or sha256(image_path) != case["sha256"]):
        raise ValueError("public fixture path or checksum changed")
    output = args.output / f"case-{args.worker:02d}"
    durable_directory(output)
    jpeg = jpeglib.read_dct(str(image_path))
    coefficients = np.asarray(jpeg.Y)
    quant = np.asarray(jpeg.get_component_qt(0))
    fixture_path = output / "coefficients.bin"
    fixture(fixture_path, coefficients, quant)
    fixture_digest = sha256(fixture_path)
    nonzero_ac = int(
        np.count_nonzero(coefficients)
        - np.count_nonzero(coefficients[:, :, 0, 0])
    )
    identity = json.loads((args.output / "identity.json").read_text())
    legacy_rows = identity.get("legacy_result_sha256", {})
    cached = {}
    contexts = {}
    for rate in RATES:
        result_path = output / f"result-{rate}.json"
        context = cache_context(fixture_digest, case, coefficients.size,
                                rate, rate * nonzero_ac, args.probe)
        contexts[rate] = context
        if args.resume:
            key = str(result_path.relative_to(args.output))
            pinned = legacy_rows.get(key)
            legacy = pinned["result"] if isinstance(pinned, dict) and pinned.get("fixture") == fixture_digest else None
            row = load_result(result_path, context, legacy)
            if row is not None:
                cached[rate] = row
    information = None
    if len(cached) != len(RATES):
        path = output / "reference-fi.npy"
        context = cache_context(fixture_digest, case, coefficients.size)
        if args.resume:
            information = load_information(path, context, coefficients.shape)
        if information is None:
            print("computing reference Fisher information", flush=True)
            information = conseal.jmipod.compute_cost(coefficients, quant)
            if not valid_information(information, coefficients.shape):
                raise ValueError("oracle Fisher information is invalid")
            save_information(path, information, context)
    results = []
    for rate in RATES:
        stage = "retained" if rate in cached else "computing"
        print(f"rate {rate}: {stage}", flush=True)
        result = cached.get(rate)
        if result is None:
            result = compare_rate(coefficients, quant, information, nonzero_ac,
                                  rate, fixture_path, output, args.probe,
                                  args.case_seconds)
            path = output / f"result-{rate}.json"
            write_json(path.with_suffix(".meta.json"), {
                "context": contexts[rate], "sha256": sha256(path),
                "producer_controller_sha256": sha256(Path(__file__)),
            })
        results.append(result)
    write_json(output / "case.json", {
        "fixture": case, "coefficient_shape": list(coefficients.shape),
        "nonzero_ac": nonzero_ac, "results": results,
    })
    print(json.dumps({
        "case": args.worker, "passes": all(r["passes"] for r in results),
    }), flush=True)


def dep_info_sources(probe, root=ROOT):
    """The sources Cargo built `probe` from: its dep-info file `probe.d` names
    the binary, a colon and every source (spaces escaped by backslashes).
    Each must lie under `root`; returns their paths relative to it."""
    text = probe.with_name(probe.name + ".d").read_text()
    head, separator, tail = text.partition(": ")
    if not separator or Path(head.replace("\\ ", " ")).resolve() != probe.resolve():
        raise ValueError(f"the dep-info of {probe} names another binary")
    names = []
    for token in tail.replace("\\ ", "\0").split():
        source = Path(token.replace("\0", " ")).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"the probe was built from {source}, outside {root}")
        names.append(source.relative_to(root))
    if not names:
        raise ValueError(f"the dep-info of {probe} lists no source")
    return sorted(set(names))


def check_probe(probe, root=ROOT):
    """Refuses a probe older than any source it was built from: an edit after
    the last build would not be in the binary the campaign runs."""
    built = probe.stat().st_mtime_ns
    for name in dep_info_sources(probe, root):
        if (root / name).stat().st_mtime_ns > built:
            raise ValueError(f"the probe {probe} is older than {name}; rebuild it")


def source_identity(probe=DEFAULT_PROBE, root=ROOT):
    """SHA-256 of every source of the probe, of the campaign's other inputs and
    of this script, by path relative to `root`."""
    names = set(dep_info_sources(probe, root)) | {Path(name) for name in CAMPAIGN_FILES}
    script = Path(__file__).resolve()
    if script.is_relative_to(root):
        names.add(script.relative_to(root))
    return {str(name): sha256(root / name) for name in sorted(names)}


def compare_sources(previous, current, script):
    """A resumed campaign lists the same sources in both directions, with the
    same digests, the controller script excepted."""
    added = sorted(set(current) - set(previous))
    removed = sorted(set(previous) - set(current))
    if added or removed:
        raise ValueError(f"the probe's sources changed: added {added}, removed {removed}")
    for name, checksum in previous.items():
        if name != script and current[name] != checksum:
            raise ValueError(f"numerical source changed: {name}")


def prepare_campaign(args):
    durable_directory(args.output)
    check_probe(args.probe)
    identity = source_identity(args.probe)
    current = {
        "calculation_contract": calculation_contract(),
        "checkpoint_contract": checkpoint_contract(),
        "sources": identity, "driver_sha256": sha256(args.probe),
        "manifest_sha256": args.manifest_sha256,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("conseal", "jpeglib", "numpy", "scipy")
        },
        "policy": ("Both for every coefficient, including DC; "
                   "public oracle has no wet-mask argument"),
        "lambda": ("inferred from reference beta and FI, "
                   "with the common FI scale divided by 20"),
    }
    identity_path = args.output / "identity.json"
    if identity_path.exists():
        if not args.resume:
            raise ValueError("output exists; use --resume or a new folder")
        previous = json.loads(identity_path.read_text())
        if "checkpoint_contract" in previous:
            for key in ("calculation_contract", "checkpoint_contract"):
                if previous.get(key) != current[key]:
                    raise ValueError(f"checkpoint checker changed: {key}")
            current["legacy_result_sha256"] = previous.get(
                "legacy_result_sha256", {}
            )
        else:
            script = str(Path(__file__).resolve().relative_to(ROOT))
            if (previous["sources"].get(script) != LEGACY_CONTROLLER
                    or current["calculation_contract"] != LEGACY_CALCULATION):
                raise ValueError("legacy numerical contract is unverified")
            inventory = json.loads((ROOT / "target/jmipod-reading"
                                    / "recovery-inventory.json").read_text())
            if (inventory["controller_sha256"] != LEGACY_CONTROLLER
                    or inventory["numerical_contract_sha256"]
                    != LEGACY_CALCULATION):
                raise ValueError("recovery inventory identity differs")
            legacy = {}
            for row in inventory["results"]:
                if row["state"] != "retained_valid":
                    continue
                path = ROOT / row["path"]
                if sha256(path) == row["sha256"]:
                    original_fixture = path.with_name("coefficients.bin")
                    if original_fixture.is_file():
                        legacy[str(path.relative_to(args.output))] = {
                            "result": row["sha256"], "fixture": sha256(original_fixture),
                        }
            current["legacy_result_sha256"] = legacy
        compare_sources(previous["sources"], current["sources"],
                        str(Path(__file__).resolve().relative_to(ROOT)))
        recorded_manifest = previous.get("manifest_sha256")
        if recorded_manifest is None and "checkpoint_contract" not in previous:
            recorded_manifest = previous["sources"].get("validation/public-cases.json")
        if recorded_manifest != current["manifest_sha256"]:
            raise ValueError("the campaign manifest differs or its previous bytes are unverified")
        for key in ("driver_sha256", "versions", "policy", "lambda"):
            if previous.get(key) != current[key]:
                raise ValueError(f"oracle campaign identity changed: {key}")
        archived = args.output / f"identity-{sha256(identity_path)[:16]}.json"
        if (not archived.exists()
                or sha256(archived) != sha256(identity_path)):
            with durable_output(archived, "wb") as stream:
                stream.write(identity_path.read_bytes())
    write_json(identity_path, current)
    return identity


def group_running(group):
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            text = (entry / "stat").read_text()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        fields = text[text.rfind(")") + 2:].split()
        if int(fields[2]) == group and fields[0] not in {"Z", "X"}:
            return True
    return False


def stop_jobs(jobs):
    """Terminate and reap owned process groups, including Rust children."""
    for _index, job, _peak, _log in jobs:
        try:
            os.killpg(job.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _index, job, _peak, log in jobs:
        try:
            try:
                job.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(job.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            job.wait(timeout=2)
            deadline = time.monotonic() + 2
            while group_running(job.pid):
                if time.monotonic() >= deadline:
                    raise RuntimeError("owned worker group did not terminate")
                time.sleep(0.01)
        finally:
            log.close()


def requeue_or_fail(indexes, attempts, limit):
    """The cases stopped for resource recovery that start again, and those
    that have used up their `limit` attempts."""
    again = [index for index in indexes if attempts.get(index, 0) < limit]
    spent = [index for index in indexes if attempts.get(index, 0) >= limit]
    return again, spent


def end_overdue(active, started, now, limit):
    """Stops the jobs of `active` still running longer than `limit` seconds at
    `now` and returns their case indexes; `active` keeps the others. A job that
    has exited is not overdue, however late the pass sees it: the caller records
    it by its exit status."""
    overdue = [item for item in active
               if now - started[item[0]] > limit and item[1].poll() is None]
    if overdue:
        stop_jobs(overdue)
        active[:] = [item for item in active if item not in overdue]
    return [item[0] for item in overdue]


def collect_exits(active, completed, failed, reasons):
    """Records every job of `active` that has ended by its exit status and
    takes it out of `active`."""
    for item in active[:]:
        index, job, _peak, _log = item
        code = job.poll()
        if code is None:
            continue
        stop_jobs([item])
        (completed if code == 0 else failed).append(index)
        if code != 0:
            reasons[index] = f"exit {code}"
        active.remove(item)
        print(f"case {index}: exit {code}", flush=True)


@contextmanager
def supervisor_signals():
    # Defer cancellation until ownership of any newly spawned job is recorded.
    # Raising from a signal handler can interrupt Popen -> active.append.
    cancelled = [None]
    watched = (signal.SIGINT, signal.SIGTERM)
    previous = {kind: signal.getsignal(kind) for kind in watched}

    def receive(kind, _frame):
        if cancelled[0] is None:
            cancelled[0] = kind

    for kind in watched:
        signal.signal(kind, receive)
    try:
        yield cancelled
    finally:
        for kind, handler in previous.items():
            signal.signal(kind, handler)


def supervise(args, manifest, cancelled):
    identity = prepare_campaign(args)
    indexes = args.cases
    if indexes is None:
        indexes = range(len(manifest["cases"]))
    pending = list(indexes)
    active = []
    completed = []
    failed = []
    reasons = {}
    attempts = {}
    started = {}
    environment = os.environ.copy()
    environment.update({
        "NUMBA_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1", "TMPDIR": str(args.output),
        "NUMBA_CACHE_DIR": str(args.output / "numba-cache"),
    })
    observed = memory()

    def write_progress(running, waiting):
        write_json(args.output / "progress.json", {
            "completed": completed, "failed": failed,
            "failure_reasons": {str(k): v for k, v in reasons.items()},
            "active": running, "pending": waiting, **observed,
        })

    previous_swap = None
    previous_sample = time.monotonic()
    swap_intervals = 0
    try:
        while pending or active:
            if cancelled[0] is not None:
                return 128 + cancelled[0]
            observed = memory()
            now = time.monotonic()
            if previous_swap is not None:
                delta_swap = observed["SwapBytes"] - previous_swap
                rate = delta_swap / (now - previous_sample)
                # Two consecutive intervals at >=0.1% of RAM/s are sustained
                # swap load, distinct from isolated background page-outs.
                sustained = rate >= observed["MemTotal"] * 0.001
                swap_intervals = swap_intervals + 1 if sustained else 0
            previous_swap = observed["SwapBytes"]
            previous_sample = now
            # Exits first: a job that ended is recorded by its exit status,
            # however late this pass comes and whatever the memory says, and
            # only a job still running is stopped for memory or time.
            collect_exits(active, completed, failed, reasons)
            write_progress([item[0] for item in active], pending)
            with (args.output / "resources.jsonl").open("a") as log:
                sample = {"unix_seconds": time.time(), **observed}
                log.write(json.dumps(sample) + "\n")
                log.flush()
                os.fsync(log.fileno())
            pressure = (swap_intervals >= 2
                        or observed["MemoryFullAvg10"] >= 5.0)
            low_reserve = (observed["MemAvailable"]
                           < observed["MemTotal"] * 0.05)
            if pressure or low_reserve:
                # Once more, for a job that ended while the records were written.
                collect_exits(active, completed, failed, reasons)
                if active:
                    print("resource recovery: ending workers", flush=True)
                    stop_jobs(active)
                    again, spent = requeue_or_fail(
                        [item[0] for item in active], attempts, args.attempts)
                    for index in spent:
                        failed.append(index)
                        reasons[index] = (f"stopped for memory in all "
                                          f"{attempts[index]} attempts")
                        print(f"case {index}: failed, {reasons[index]}", flush=True)
                    pending = again + pending
                    active.clear()
                time.sleep(5)
                continue
            for index in end_overdue(active, started, time.monotonic(),
                                     args.case_seconds):
                failed.append(index)
                reasons[index] = f"exceeded {args.case_seconds} s"
                print(f"case {index}: failed, {reasons[index]}", flush=True)
            while pending and len(active) < args.jobs:
                if cancelled[0] is not None:
                    return 128 + cancelled[0]
                index = pending[0]
                case = manifest["cases"][index]
                pixels = ((case["width"]+7)//8*8) * ((case["height"]+7)//8*8)
                expected_peak = pixels * 384 + 512 * 1024**2
                reserved = sum(item[2] for item in active)
                reserve = observed["MemTotal"] * 0.05
                headroom = observed["MemAvailable"] - reserve
                if expected_peak + reserved > headroom:
                    break
                log = (args.output / f"case-{index:02d}.log").open("w")
                command = [
                    sys.executable, "-I", str(Path(__file__).resolve()),
                    "--manifest", str(args.manifest), "--manifest-sha256", args.manifest_sha256,
                    "--output", str(args.output), "--public-root", manifest["public_root"],
                    "--worker", str(index), "--probe", str(args.probe),
                    "--case-seconds", str(args.case_seconds),
                ]
                if args.resume:
                    command.append("--resume")
                try:
                    job = subprocess.Popen(
                        command, stdout=log, stderr=subprocess.STDOUT,
                        env=environment, start_new_session=True,
                    )
                except BaseException:
                    log.close()
                    raise
                active.append((index, job, expected_peak, log))
                attempts[index] = attempts.get(index, 0) + 1
                started[index] = time.monotonic()
                pending.pop(0)
                if cancelled[0] is not None:
                    return 128 + cancelled[0]
                # Stagger large NumPy/LLVM allocations and resample all RAM
                # before admitting another worker.
                break
            if not active and pending:
                raise RuntimeError("no image job fits shared RAM; retry later")
            if active:
                time.sleep(5)
    finally:
        # The last word on the progress: nothing runs any more, a case that
        # has ended is recorded and one stopped here is still to be done
        # (AUD-023-FUN011).
        collect_exits(active, completed, failed, reasons)
        interrupted = [item[0] for item in active]
        stop_jobs(active)
        write_progress([], interrupted + pending)
    if cancelled[0] is not None:
        return 128 + cancelled[0]
    check_probe(args.probe)
    if source_identity(args.probe) != identity:
        raise RuntimeError("reviewed sources changed during comparison")
    rows = []
    for index in completed:
        folder = args.output / f"case-{index:02d}"
        rows.extend(json.loads((folder / f"result-{rate}.json").read_text())
                    for rate in RATES)
    summary = {
        "completed_images": len(completed), "failed_images": failed,
        "failure_reasons": {str(k): v for k, v in reasons.items()},
        "comparisons": len(rows),
        "passes": bool(rows) and not failed and all(row["passes"] for row in rows),
        "results": rows,
    }
    write_json(args.output / "summary.json", summary)
    print(json.dumps({
        key: value for key, value in summary.items() if key != "results"
    }), flush=True)
    return 0 if summary["passes"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path,
                        default=ROOT / "validation/public-cases.json")
    parser.add_argument("--manifest-sha256", help=argparse.SUPPRESS)
    parser.add_argument("--public-root", type=Path, help="directory containing the public JPEG fixture files")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int,
                        default=len(os.sched_getaffinity(0)))
    parser.add_argument("--cases", type=int, nargs="+")
    parser.add_argument("--worker", type=int)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--probe", type=Path, default=DEFAULT_PROBE,
                        help="the jmipod_probe binary; its dep-info file sits next to it")
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS,
                        help="starts of a case at most, restarts after memory recovery included")
    parser.add_argument("--case-seconds", type=int, default=DEFAULT_CASE_SECONDS,
                        help="wall-clock seconds of one attempt of a case")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
    if args.attempts < 1 or args.case_seconds < 1:
        parser.error("attempts and case seconds must be positive")
    args.probe = args.probe.resolve()
    raw_manifest = args.manifest.read_bytes()
    digest = hashlib.sha256(raw_manifest).hexdigest()
    if args.manifest_sha256 is not None and args.manifest_sha256 != digest:
        parser.error("manifest changed while the campaign was running")
    args.manifest_sha256 = digest
    manifest = json.loads(raw_manifest)
    public_root = args.public_root or manifest.get("public_root")
    if not public_root or not Path(public_root).is_dir():
        parser.error("set --public-root to the directory containing the public fixtures")
    manifest["public_root"] = str(Path(public_root).resolve())
    if not isinstance(manifest.get("cases"), list) or not manifest["cases"]:
        parser.error("the campaign manifest requires at least one case")
    indexes = ([args.worker] if args.worker is not None else args.cases)
    if indexes is not None:
        if len(indexes) != len(set(indexes)):
            parser.error("case indexes must be distinct")
        if any(index < 0 or index >= len(manifest["cases"])
               for index in indexes):
            parser.error("case index is out of range")
    if args.worker is not None:
        worker(args, manifest)
        return 0
    durable_directory(args.output)
    with supervisor_signals() as cancelled:
        with (args.output / ".campaign.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("this output is already in use") from error
            return supervise(args, manifest, cancelled)


if __name__ == "__main__":
    raise SystemExit(main())

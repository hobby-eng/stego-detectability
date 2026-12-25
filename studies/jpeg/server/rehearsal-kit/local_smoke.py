"""Run the JPEG writer, detector and development seal on generated files."""
import argparse
import hashlib
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--lab", required=True, type=Path)
parser.add_argument("--work", required=True, type=Path, help="new directory for synthetic data and receipts")
parser.add_argument("--sca-tool", type=Path, help="exercise DCTR and SCA-DCTR as well")
args = parser.parse_args()
here = Path(__file__).resolve().parent
server, lab, work = here.parent, args.lab.resolve(), args.work.resolve()
work.mkdir(parents=True)
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["VOLUME"] = str(work)
photos = work / "photos"
photos.mkdir(exist_ok=True)
def run(script, *args):
    subprocess.run([sys.executable, "-I", str(server / script), *map(str, args)], check=True)
variant = "m1ju-full-0.1"
coin = "m2ju-grow1-0.1"
twin = "nm2ju-grow1-0.1"
run("main_variants.py", "--finalist", "juniward|full", "--variants", work/"variants.generated.json",
    "--families", work/"families.generated.json")
run("main_variants.py", "--check", "--variants", work/"variants.generated.json",
    "--families", work/"families.generated.json")
generated = json.loads((work / "variants.generated.json").read_text())
specs = [next(v for v in generated if v["name"] == variant)]
for name, rule in ((coin, "grow1,coder=binary"), (twin, "grow1,coder=binary,hidden=max")):
    specs.append(dict(name=name, rule=rule, writer="stego-core", model="juniward", bytes="rate:0.1",
                      splits=["train", "test"] if name == variant else ["train"],
                      **({"max_photos": {"B": 0}} if name != variant else {}), **({"seed_of": coin} if name == twin else {})))
(work / "variants.json").write_text(json.dumps(specs))
families = [dict(name="m1ju-full", mode=1, model="juniward", profile="full", rungs=[variant],
                 stage1=[variant], stage2=[variant], test=[variant])]
(work / "families.json").write_text(json.dumps(families))
os.environ["REHEARSAL_VAL_DEVICES"] = "device-2,device-3"
os.environ["REHEARSAL_VAL_HALVES"] = "device-2=A,device-3=B"
rows = []
for pid, part in enumerate(("train", "train", "A", "B", "test")):
    rng = np.random.default_rng(101 + pid)
    data = rng.integers(28, 228, size=(520, 520, 3), dtype=np.uint8)
    path = f"{pid}.jpg"
    Image.fromarray(data).save(photos / path, quality=95, subsampling=2)
    device = f"device-{pid}"
    if part == "train":
        sys.path.insert(0, str(server))
        from base import is_val
        while is_val(device):
            device += "x"
    rows.append(dict(path=path, split="train" if part in ("A", "B") else part, device=device, band="high", group="primary", make="Synthetic", model="Fixture",
                     megapixels=0.2704, quality=95, set="synthetic", width=520, height=520))
(work / "photo-digests.json").write_text(json.dumps({
    row["path"]: hashlib.sha256((photos / row["path"]).read_bytes()).hexdigest() for row in rows
}))
(work / "roster.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
with (work / "census.csv").open("w") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
# The partition settings the census was cut with, as the CPU stage records them; the seal compares them with
# every training run's.
(work / "census-partition.json").write_text(json.dumps(
    {k: os.environ[k] for k in ("REHEARSAL_VAL_DEVICES", "REHEARSAL_VAL_HALVES") if k in os.environ}, sort_keys=True))
run("scenes.py", "--list", work/"roster.jsonl", "--photos", photos, "--out", work/"scenes.json", "--jobs", 1)
run("make_stego.py", "--census", work/"census.csv", "--photos", photos, "--work", work, "--variants", work/"variants.json", "--lab", lab, "--jobs", 1)
written = {(r["path"], r["variant"]): r for r in map(json.loads, (work/"stego.jsonl").read_text().splitlines())}
bad = [r for r in written.values() if r["status"] != "ok"]
assert not bad, bad[:4]
assert len(written) == 7
for row in rows:
    if row["device"] != "device-3":
        continue
    path = row["path"]
    assert written[path, twin]["stats"]["secret_bytes"] > 0 and written[path, coin]["stats"]["secret_bytes"] == 0
    with np.load(work/"changes"/coin/(path+".npz")) as c, np.load(work/"changes"/twin/(path+".npz")) as h:
        assert np.array_equal(c["index"], h["index"])
run("windows.py", "--census", work/"census.csv", "--photos", photos, "--work", work, "--costs-tool", "/bin/false", "--jobs", 1,
    "--estimated", 1, "--oracle", 0, "--random", 0)
run_dir = work/"runs"/f"B1-{variant}"
run("train.py", "--work", work, "--out", run_dir, "--variants", variant, "--model", "efficientnet_b0", "--color",
    "--stem-stride", 2, "--epochs", 1, "--batch-pairs", 1, "--workers", 0, "--threads", 1, "--crop", 64)
run("score_grid.py", "--work", work, "--photos", photos, "--census", work/"census.csv", "--run", run_dir,
    "--variants", variant, "--out", work/"scores"/f"B1-{variant}.jsonl", "--batch", 2)
# Release the CPU tensors and Torch allocator before the classical detectors run.
subprocess.run([sys.executable, "-I", "-c", """import sys
from pathlib import Path

server, work, variant = sys.argv[1:]
sys.path.insert(0, server)
from train import JIN_WEIGHTS

if Path(JIN_WEIGHTS).is_file():
    # Keep the CPU rehearsal bounded. Use the normal checkpoint and input on a small A patch.
    import torch
    from train import Pairs, dct_matrix, inputs, load_rows, make_model

    torch.set_num_threads(1)
    torch.set_float32_matmul_precision("highest")
    model = make_model("srnet-jin", True, False, 2).eval()
    windows = load_rows(work, [variant], {"estimated"}, set())
    sample = next(r for r in windows if r["device"] == "device-2")
    cover, stego, tables, pmap, chroma, _ = Pairs(work, [sample], False, False)[0]
    image_pair = inputs(cover[None], stego[None], tables[None], pmap[None], chroma[None],
                        dct_matrix(), torch.device("cpu"), False, False)
    with torch.no_grad():
        logits = model(image_pair[:, :, :64, :64])
    assert logits.shape == (2, 2) and torch.isfinite(logits).all()
    print("SRNet: pinned checkpoint produced finite FP32 scores on the saved JPEG pair", flush=True)
else:
    print("SRNet: skipped because the pinned checkpoint was not supplied", flush=True)
""", str(server), str(work), variant], check=True)
run("targeted.py", "--work", work, "--photos", photos, "--census", work/"census.csv", "--jobs", 1)
if args.sca_tool:
    dctr_args = ("--work", work, "--photos", photos, "--census", work/"census.csv", "--family", "m1ju-full",
                 "--lab", lab, "--sca-tool", args.sca_tool.resolve(), "--jobs", 1, "--train-photos", 2)
    run("dctr_judge.py", "features", *dctr_args)
    run("dctr_judge.py", "train", *dctr_args)
    run("dctr_judge.py", "score", *dctr_args, "--parts", "A,B")
run("admit.py", "--work", work, "--stage", "dev")
run("seal.py", "write", "--work", work)
run("seal.py", "check", "--work", work)
seal = work / "dev-seal.json"
(work / "RECORDED-dev").write_text(hashlib.sha256(seal.read_bytes()).hexdigest() + "\n")
run("admit.py", "--work", work, "--stage", "confirm", "--open-test")
confirmed = json.loads((work / "admit-confirm.json").read_text())
assert confirmed.get("nothing_to_confirm") is True
for file in (work / "scores").glob("*.jsonl"):
    assert all(json.loads(line)["part"] != "test" for line in file.read_text().splitlines())
run("final_report.py", "--work", work, "--local-preview")
run("figures.py", "--work", work, "--stage", "dev", "--local-preview")
# A green run says nothing of a step it left out (AUD-023-DOC010).
weights = [folder / "weights/jin_srnet.ckpt" for folder in (server, server.parent)]  # a package, or the repository
optional = {"SRNet scores (pinned checkpoint)": any(path.is_file() for path in weights),
            "judges D and E (--sca-tool)": args.sca_tool is not None}
print("optional steps: " + "; ".join(f"{step} {'done' if ran else 'SKIPPED'}" for step, ran in optional.items()), flush=True)
print("SYNTHETIC SMOKE PASSED", flush=True)

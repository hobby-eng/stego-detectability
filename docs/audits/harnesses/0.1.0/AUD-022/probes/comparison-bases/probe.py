"""AUD-020-DOC005 re-check on a real final_report.Run: two Mode 1 finalists, one rung, judge B. Half A holds
40 scenes; 20 of them have a second, near-identical photo (scenes.json), so the writer's plan assigns 60
half-A photos per variant while the cohort (one photo per scene, base.representatives) is 40. Every cohort
photo is scored; 2 non-cohort photos of the second finalist are refused for capacity. Prints the
comparison row as the report renders it. Usage: probe.py SERVER_DIR WORK_DIR"""
import csv
import json
import os
import shutil
import sys
from pathlib import Path

server, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(server))
from base import part_of  # noqa: E402

if work.exists():
    shutil.rmtree(work)
(work / "scores").mkdir(parents=True)


def devices(prefix, count, part):
    out, k = [], 0
    while len(out) < count:
        if part_of("train", f"{prefix}{k}") == part:
            out.append(f"{prefix}{k}")
        k += 1
    return out


a_devices, b_devices = devices("vision:A", 10, "A"), devices("vision:B", 30, "B")
rows, scenes = [], []
for i in range(40):
    rows.append(dict(path=f"A/p{i:02d}.jpg", split="train", device=a_devices[i % 10]))
    if i < 20:
        rows.append(dict(path=f"A/p{i:02d}-twin.jpg", split="train", device=a_devices[i % 10]))
        scenes.append([f"A/p{i:02d}.jpg", f"A/p{i:02d}-twin.jpg"])
for i in range(30):
    rows.append(dict(path=f"B/b{i:02d}.jpg", split="train", device=b_devices[i]))
fields = ["path", "set", "make", "model", "device", "quality", "progressive", "megapixels", "width", "height",
          "band", "split", "train_ok", "group", "reason", "scene"]
with open(work / "census.csv", "w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for r in rows:
        writer.writerow(dict(r, set="synthetic", make="M", model="X", quality=95, progressive=False, megapixels=12.0,
                             width=4000, height=3000, band="95-96", train_ok=True, group="primary", reason="", scene=""))
(work / "scenes.json").write_text(json.dumps(dict(groups=scenes)))
families = [dict(name=f, mode=1, rungs=[f"{f}-0.05"]) for f in ("m1ju-a", "m1ju-b")]
(work / "families.json").write_text(json.dumps(families))
(work / "variants.json").write_text(json.dumps([dict(name=f"{f}-0.05", splits=["train"]) for f in ("m1ju-a", "m1ju-b")]))
sys.path.insert(0, str(server))
from base import representatives  # noqa: E402
cohort = representatives(work / "census.csv", work / "scenes.json")
with open(work / "stego.jsonl", "w") as stream:
    for f in ("m1ju-a", "m1ju-b"):
        for r in rows:
            if part_of(r["split"], r["device"]) != "A":
                continue
            refused = f == "m1ju-b" and r["path"] in ("A/p00-twin.jpg", "A/p01-twin.jpg")
            stream.write(json.dumps(dict(path=r["path"], variant=f"{f}-0.05", status="refused-capacity" if refused else "ok",
                                         output_written=not refused)) + "\n")
refused_paths = {"A/p00-twin.jpg", "A/p01-twin.jpg"}
for f, caught in (("m1ju-a", 1.0), ("m1ju-b", 0.0)):
    with open(work / "scores" / f"B1-{f}-0.05.jsonl", "w") as stream:
        for part in ("A", "B"):
            for p, r in cohort[part].items():
                for variant, value in (("original", 0.1), (f"{f}-0.05", caught)):
                    if part == "B" and variant != "original":
                        continue
                    if variant != "original" and f == "m1ju-b" and p in refused_paths:
                        continue  # a photo refused for capacity has no stego to score
                    stream.write(json.dumps(dict(path=p, variant=variant, part=part, device=r["device"], band="95-96",
                                                 max=value, mean=value, top5=value)) + "\n")
dev = dict(families={f: dict(mode=1, loads=["0.05"], chosen_models={"0.05": {"B": f"B1-{f}-0.05"}})
                     for f in ("m1ju-a", "m1ju-b")},
           pooling={f"{f}|B": dict(pool="max") for f in ("m1ju-a", "m1ju-b")})
(work / "admit-dev.json").write_text(json.dumps(dev))
import final_report  # noqa: E402
run = final_report.Run(str(work))
print("refused photos in the cohort:", sorted(refused_paths & set(run.cohort["A"])))
print("cohort A photos:", len(run.cohort["A"]), "; plan A photos per variant:",
      {k[0]: len(v) for k, v in run.assigned.items() if k[1] == "A"})
out, lines = final_report.comparisons(run)
print("\n".join(lines))
print(json.dumps([r for r in out if "difference" in r], indent=None))

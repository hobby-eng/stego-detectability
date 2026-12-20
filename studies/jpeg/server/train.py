"""Trains a detector of the real program's changes on windows of whole photos (protocol 3.3, section 8.1).

Pairs: a window of an original photo and the same window with one variant's changes (windows.py, or
screen.py for the screening). Windows that hold changes are trained on as "clean - stego" pairs; with
--clean-negatives, a random window into which the variant wrote nothing is trained on as a clean
negative with weight 0.5 (section 7). With --color the network sees three channels, luminance and the
two chroma layers of the window (judge B, section 8.1); the program changes luminance only. The choice
of the best epoch uses the validation devices (half A of common.is_val) of the training split, never
the test devices: by P_E for the curriculum stages, by the share caught at 1 % false alarms for the
per-rung fine-tunes (--metric tpr1). A curriculum is a sequence of calls: the largest records first
from ImageNet weights, then the others with --init.

  python train.py --work /workspace/real-stego --variants ju-hi --out runs/stage1 --pretrained --color
  python train.py --work ... --variants a,b,c --init runs/stage1/best.pt --out runs/stage2 --color \
      [--bands 95-96] [--kinds oracle,estimated] [--sca] [--clean-negatives] [--model efficientnet_b4]
  python train.py ... --init runs/stage2/best.pt --metric tpr1 --epochs 15 --patience 3 --plateau 2
"""
import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

# python -I leaves this folder out of the import path; common.py lives here. It comes after the
# interpreter's own folders, so that no file beside this one stands in for an installed module (timm and
# sealwatch are imported late; AUD-020-BLD001).
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(_HERE)
from base import common_training, partition_settings, threshold_at  # noqa: E402
from common import SIDE, block_map, bootstrap, decompress, dct_matrix, is_val, pe_auc, val_half  # noqa: E402
from logs import read_csv, read_json  # noqa: E402
from seal import TRAINING_FILES, training_receipt  # noqa: E402
from workdone import tick  # noqa: E402
from windows import apply_codes, window_hash  # noqa: E402

# Every module of this folder appends it after the installed packages; this keeps it last whatever an
# import did, before the libraries imported below.
sys.path[:] = [p for p in sys.path if p != _HERE] + [_HERE]

D = dct_matrix().numpy().astype(np.float64)
NEGATIVE_WEIGHT = 0.5  # weight of a clean window without a pair (protocol 3.3, section 7)


def chroma_pixels(cb, cr, tables, side=SIDE * 8):
    """Two chroma layers of a window, (R, C, 8, 8) coefficients each with their (2, 8, 8) tables, as
    pixels / 64 stretched to the luminance size by repetition: (2, side, side) float32."""
    out = np.zeros((2, side, side), np.float32)
    for k, c in enumerate((cb, cr)):
        c = c.astype(np.float64)
        rows, cols = c.shape[:2]
        p = np.einsum("ky,rckl,lx->rycx", D, c * tables[k], D).reshape(rows * 8, cols * 8) / 64.0
        p = np.repeat(np.repeat(p, max(1, side // (rows * 8)), 0), max(1, side // (cols * 8)), 1)[:side, :side]
        out[k, :p.shape[0], :p.shape[1]] = p
    return out


def chroma_of(tiles, key):
    """The window's two chroma layers (chroma_pixels) from its tiles; zeros for a grey photo (no
    chroma tiles)."""
    cqt_path = os.path.join(tiles, key + ".cqt.npy")
    if not os.path.exists(cqt_path):
        return np.zeros((2, SIDE * 8, SIDE * 8), np.float32)
    q = np.load(cqt_path).astype(np.float64)
    # (2, 8, 8): Cb's and Cr's own tables; a single (8, 8) table from older windows serves both.
    tables = q if q.ndim == 3 else np.stack([q, q])
    return chroma_pixels(np.load(os.path.join(tiles, f"{key}.cb.npy")), np.load(os.path.join(tiles, f"{key}.cr.npy")),
                         tables)


class Pairs(torch.utils.data.Dataset):
    """Rows of windows: a pair (clean, stego) when the row's variant changed the window, the clean
    window twice when it did not (a negative; the stego half is not used). A row with a "base"
    variant pairs that variant's window with the row variant's window instead of the clean one (the
    null test of mode 2: the decoy with coins against the same decoy with the hidden record)."""

    def __init__(self, work, rows, sca, color):
        self.work, self.rows, self.sca, self.color = work, rows, sca, color

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        tiles = os.path.join(self.work, "windows", "tiles")
        clean = np.load(os.path.join(tiles, r["key"] + ".npy"))
        qt = np.load(os.path.join(tiles, r["key"] + ".qt.npy"))
        cover = apply_codes(clean, self.work, r["base"], r["key"]) if r.get("base") else clean
        stego = apply_codes(clean, self.work, r["variant"], r["key"])
        p = np.load(os.path.join(tiles, r["key"] + ".p.npy")).astype(np.float32) if self.sca \
            else np.zeros((1,), np.float32)
        chroma = np.zeros((1,), np.float32)
        if self.color:
            codes = os.path.join(self.work, "windows", "codes")
            base = os.path.join(codes, r["base"]) if r.get("base") else tiles
            chroma = np.stack([chroma_of(base, r["key"]), chroma_of(os.path.join(codes, r["variant"]), r["key"])])
        return (torch.from_numpy(cover), torch.from_numpy(stego), torch.from_numpy(qt), torch.from_numpy(p),
                torch.from_numpy(chroma), i)


def augment(x, ks, flips):
    """The same flip and rotation for both images of a pair; x is (2B, C, H, W): covers, stegos."""
    b = len(ks)
    out = []
    for j in range(2 * b):
        img = x[j]
        if flips[j % b]:
            img = torch.flip(img, dims=(2,))
        out.append(torch.rot90(img, ks[j % b], dims=(1, 2)))
    return torch.stack(out)


def inputs(cover, stego, qt, p, chroma, d, device, sca, color):
    """Network input (2B, C, H, W) of a pair batch: covers then stegos; channel 0 luminance, then the
    two chroma layers (--color, the same for both halves), then the change map (--sca)."""
    coef = torch.cat([cover, stego]).to(device, non_blocking=True)
    q = torch.cat([qt, qt]).to(device, non_blocking=True)
    x = decompress(coef, q, d) / 64.0
    if color:
        c = chroma.to(device, non_blocking=True)
        x = torch.cat([x, torch.cat([c[:, 0], c[:, 1]] if c.ndim == 5 else [c, c])], dim=1)
    if sca:
        m = block_map(torch.cat([p, p]).to(device), scale=10.0)
        x = torch.cat([x, m], dim=1)
    return x


class Rescaled(torch.nn.Module):
    """SRNet from Jin's weights expects pixels in [0, 1]; the input here is (pixel - 128) / 64."""

    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        return self.net((x * 64.0 + 128.0) / 255.0)


# Jin's SRNet weights (protocol 3.3, section 8.1), packed next to the scripts: the file is checked
# against the protocol's SHA-256 before it is loaded, never downloaded on the fly.
JIN_WEIGHTS = next((p for p in (os.path.join(_HERE, "weights", "jin_srnet.ckpt"),
                                os.path.join(_HERE, "..", "weights", "jin_srnet.ckpt"))
                    if os.path.isfile(p)), os.path.join(_HERE, "weights", "jin_srnet.ckpt"))
JIN_SHA256 = "1562673ff66fe14e47244dbaadcd250ed8c77d57f1a0ca598d73e255c32214e3"
JIN_SOURCE = "https://github.com/DDELab/deepsteganalysis/releases/download/v0.1/jin_srnet.ckpt"


def jin_weights(path=JIN_WEIGHTS):
    """The checked path of Jin's weights; exits when the file is missing or differs."""
    if not os.path.exists(path):
        sys.exit(f"Jin's SRNet weights are missing: {path} (pack.sh packs them)")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != JIN_SHA256:
        sys.exit(f"{path}: SHA-256 {h.hexdigest()}, the protocol names {JIN_SHA256}")
    return path


def make_model(name, pretrained, sca, stem_stride, color=False):
    """A timm model by name, or `srnet-jin`: judge C, SRNet (sealwatch) started from Jin's public
    weights (DDE Lab, `jin_srnet.ckpt`, checked by jin_weights; its green channel for luminance)."""
    channels = 1 + (2 if color else 0) + (1 if sca else 0)
    if name == "srnet-jin":
        if channels != 1:
            sys.exit("srnet-jin takes luminance only (protocol 3.3, judge C): drop --color and --sca")
        import sealwatch as sw  # late, so that --help works without it

        if not pretrained:
            return Rescaled(sw.nn.SRNet(in_channels=1))
        return Rescaled(sw.nn.SRNet.pretrained(jin_weights(), in_channels=1))
    import timm  # late, so that --help works without it

    config = None
    if pretrained:
        from seal import digest_of

        weights = os.environ.get("STEGO_IMAGENET_WEIGHTS")
        expected = os.environ.get("STEGO_IMAGENET_SHA256")
        if not weights or not expected or digest_of(weights) != expected:
            raise ValueError("pretraining requires a local ImageNet checkpoint with its frozen SHA-256")
        config = dict(file=weights, hf_hub_id=None, url="")
    model = timm.create_model(name, pretrained=pretrained, pretrained_cfg_overlay=config,
                              num_classes=2, in_chans=channels)
    if stem_stride != 2:
        model.conv_stem.stride = (stem_stride, stem_stride)
    return model


def pin_start(model, name, work):
    """The ImageNet start of `name`, the same for every run (protocol 3.9, section 8.1): the first run
    records the SHA-256 of the weights outside the head (the seed draws the head) in init/NAME-inC.json,
    C the input channels, and keeps its initial state beside it; a later run whose start differs stops
    before training."""
    import timm

    stem = model.state_dict()[model.pretrained_cfg.get("first_conv", "conv_stem") + ".weight"]
    name = f"{name}-in{stem.shape[1]}"  # timm adapts the stem to 1, 3 or 4 channels differently
    head = model.pretrained_cfg.get("classifier", "classifier") + "."
    h = hashlib.sha256()
    for key, tensor in sorted(model.state_dict().items()):
        if not key.startswith(head):
            h.update(key.encode())
            h.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    record = dict(model=name, backbone_sha256=h.hexdigest(), timm=timm.__version__, torch=torch.__version__,
                  source=(f"sha256:{os.environ['STEGO_IMAGENET_SHA256']}" if os.environ.get("STEGO_IMAGENET_WEIGHTS")
                          else model.pretrained_cfg.get("hf_hub_id") or model.pretrained_cfg.get("url")),
                  tag=model.pretrained_cfg.get("tag"))
    folder = os.path.join(work, "init")
    os.makedirs(folder, exist_ok=True)
    pin = os.path.join(folder, f"{name}.json")
    # Identical backbones can have independently initialized classifier heads.
    pending = os.path.join(folder, f"{name}.{os.getpid()}.part")
    with open(pending, "wb") as stream:
        torch.save(model.state_dict(), stream)
    with open(pending, "rb") as stream:
        state_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    state = f"{name}-{state_sha256}.pt"
    try:
        os.link(pending, os.path.join(folder, state))
    except FileExistsError:
        with open(os.path.join(folder, state), "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != state_sha256:
                raise ValueError(f"{state}: initial weights differ from their digest")
    finally:
        os.remove(pending)
    record.update(state=state, state_sha256=state_sha256)
    if not os.path.exists(pin):
        part = f"{pin}.{os.getpid()}.part"
        with open(part, "w") as f:
            json.dump(record, f, indent=1)
        try:
            os.link(part, pin)  # the first run to get here pins the start; a concurrent one compares
        except FileExistsError:
            pass
        os.remove(part)
    pinned = read_json(pin)
    if pinned["backbone_sha256"] != record["backbone_sha256"]:
        sys.exit(f"{name}: ImageNet start {record['backbone_sha256']} differs from the one pinned in {pin} "
                 f"({pinned['backbone_sha256']}); every run of the experiment starts from the same weights")
    return record


def halves(x, chunks):
    """Split a pair batch x = (covers, stegos) into `chunks` smaller pair batches, pairs kept together."""
    b = x.shape[0] // 2
    edges = [round(b * k / chunks) for k in range(chunks + 1)]
    return [torch.cat([x[lo:hi], x[b + lo:b + hi]]) for lo, hi in zip(edges, edges[1:]) if hi > lo]


def scores_of(model, loader, d, device, amp, sca, color, chunks=1):
    model.eval()
    cs, ss, order = [], [], []
    with torch.no_grad():
        for b, (cover, stego, qt, p, chroma, i) in enumerate(loader, 1):
            if b % 50 == 0:
                tick(b, len(loader), "scoring batches")
            x = inputs(cover, stego, qt, p, chroma, d, device, sca, color)
            probs = []
            for part in halves(x, chunks):
                logits = model(part)
                probs.append(torch.softmax(logits.float(), 1)[:, 1].cpu().numpy())
            n = [len(p_) // 2 for p_ in probs]
            cs.append(np.concatenate([p_[:k] for p_, k in zip(probs, n)]))
            ss.append(np.concatenate([p_[k:] for p_, k in zip(probs, n)]))
            order.append(i.numpy())
    model.train()
    cs, ss = np.concatenate(cs), np.concatenate(ss)
    if not (np.isfinite(cs).all() and np.isfinite(ss).all()):  # a broken network stops here (AUD-009-FUN001)
        raise ValueError("non-finite scores from the network")
    return cs, ss, np.concatenate(order)


def different_pair(work, variant, base, key, color):
    folder = os.path.join(work, "windows", "codes")
    before = os.path.join(folder, base, key)
    after = os.path.join(folder, variant, key)
    if not np.array_equal(np.sort(np.load(before + ".npy")), np.sort(np.load(after + ".npy"))):
        return True
    return color and any(not np.array_equal(np.load(before + suffix), np.load(after + suffix))
               for suffix in (".cb.npy", ".cr.npy", ".cqt.npy"))


def load_rows(work, variants, kinds, bands, split="train", base=None, *, color=True):
    """Read changed pairs. For a null pair use both variants at the same coordinates."""
    rows, seen = [], set()
    base_rows = ({r["key"]: r for r in read_csv(os.path.join(work, "windows", f"{base}.csv")) if r["split"] == split}
                 if base else {})
    for v in variants:
        for r in read_csv(os.path.join(work, "windows", f"{v}.csv")):
            key = r["key"]
            if r["split"] != split or (v, key) in seen or r["kind"] not in kinds or (bands and r["band"] not in bands):
                continue
            if base:
                peer = base_rows.get(key)
                if not peer or any(peer[k] != r[k] for k in ("path", "row", "col", "device")):
                    continue
                if (window_hash(work, v, key) != r.get("arrays_sha256")
                        or window_hash(work, base, key) != peer.get("arrays_sha256")):
                    raise ValueError(f"{key}: null window differs from its generation receipt")
                if not different_pair(work, v, base, key, color):
                    continue
                r.update(base=base, base_arrays_sha256=peer["arrays_sha256"])
            elif int(r["changes" if color else "luma_changes"]) <= 0:
                continue
            seen.add((v, key))
            r["variant"] = v
            rows.append(r)
    # The window tables are written in the order their photos finished: a stable order makes the seeded
    # shuffle give the same batches however the rows arrived (AUD-020-FUN009).
    rows.sort(key=lambda r: (variants.index(r["variant"]), r["key"]))
    return rows


def load_negatives(work, variants, bands, split="train"):
    """Clean negatives: random windows into which the variant wrote nothing, one per window place
    (the clean window is the same for every variant)."""
    rows, seen = [], set()
    for v in variants:
        for r in read_csv(os.path.join(work, "windows", f"{v}.csv")):
            if r["split"] != split or r["kind"] != "random" or int(r["changes"]) > 0 or r["key"] in seen:
                continue
            if not bands or r["band"] in bands:
                seen.add(r["key"])
                r["variant"] = v
                rows.append(r)
    rows.sort(key=lambda r: r["key"])  # a stable order, whatever order the rows were written in (AUD-020-FUN009)
    return rows


def informativeness(cs, ss, devices, rounds=1000, seed=11):
    """The criterion fixed in the protocol (section 8.1): on half A, at least 50 % of stego caught at
    1 % false alarms (the threshold from these covers), AUC >= 0.75 and the upper bound of the 95 %
    interval of P_E (bootstrap over devices) < 0.45. cs, ss: cover and stego scores of the same pairs.
    Here on windows (a training-time diagnostic); the admission applies it to whole-photo scores."""
    scores = np.concatenate([cs, ss])
    labels = np.concatenate([np.zeros(len(cs)), np.ones(len(ss))])
    groups = np.concatenate([devices, devices])
    pe, auc = pe_auc(scores, labels)
    tpr1 = caught_at(cs, ss, 0.01)
    low, high = bootstrap(lambda idx: pe_auc(scores[idx], labels[idx])[0], groups, rounds=rounds, seed=seed)
    return dict(auc=auc, pe=pe, pe_95=[low, high], tpr1=tpr1,
                informative=bool(tpr1 >= 0.5 and auc >= 0.75 and high < 0.45))


def caught_at(cs, ss, false_alarm):
    """Share of stego scores above the threshold where `false_alarm` of the clean scores lie."""
    return float((np.asarray(ss) > threshold_at(cs, false_alarm)).mean())


def add_training_args(ap):
    """The training options shared by train.py and screen_cnn.py."""
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="efficientnet_b4")
    ap.add_argument("--sca", action="store_true", help="an extra channel: the analyst's change map")
    ap.add_argument("--color", action="store_true", help="two extra channels: the window's chroma layers")
    ap.add_argument("--clean-negatives", action="store_true",
                    help="also train on random windows without changes as clean negatives (weight 0.5)")
    ap.add_argument("--init")
    ap.add_argument("--pretrained", action="store_true")
    ap.add_argument("--stem-stride", type=int, default=1)
    # Training runs until the validation measure stops improving: the learning rate halves after
    # --plateau checks without a new best, and training stops after --patience such checks, at
    # --epochs at most ("max epochs" then: no plateau reached). --max-minutes only guards a hang.
    ap.add_argument("--metric", choices=["pe", "tpr1"], default="pe",
                    help="pe: lowest P_E; tpr1: highest share caught at 1 %% false alarms (fine-tunes)")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--patience", type=int, default=5)
    ap.add_argument("--plateau", type=int, default=2)
    ap.add_argument("--warmup-steps", type=int, default=500)
    ap.add_argument("--batch-pairs", type=int, default=8)
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--crop", type=int, default=0, help="rehearsal: train on a random crop")
    ap.add_argument("--limit", type=int, default=0, help="rehearsal: at most this many pairs per part")
    ap.add_argument("--max-minutes", type=float, default=0)
    ap.add_argument("--threads", type=int, default=0)


def path_ids(paths):
    """The SHA-256 of a set of photo paths, sorted and one per line."""
    return hashlib.sha256("\n".join(sorted(paths)).encode()).hexdigest()


def determinism(a, device):
    """What a rerun must match to come close: cuDNN picks its own kernels unless told not to."""
    cuda = device.type == "cuda"
    return dict(seed=a.seed, torch=torch.__version__, cuda=torch.version.cuda,
                cudnn=torch.backends.cudnn.version() if cuda else None,
                cudnn_benchmark=torch.backends.cudnn.benchmark,
                cudnn_deterministic=torch.backends.cudnn.deterministic,
                deterministic_algorithms=torch.are_deterministic_algorithms_enabled(),
                gpu=torch.cuda.get_device_name() if cuda else None)


def training_support(train, val, negatives, used, used_negatives):
    """The pairs and photos of a run, from the indexes of the pairs and negatives the optimizer used up
    to the chosen checkpoint. photos.train and train_ids: the photos of those pairs and the SHA-256 of
    their sorted paths; admit.py compares the two seeds of a learning-curve point by it (AUD-003). The
    usable photos (those with training windows) and the clean negatives used are counted apart; a curve
    run adds the census assignment (assigned_photos) beside them (AUD-017-FUN005)."""
    trained = {train[i]["path"] for i in used}
    usable = {r["path"] for r in train}
    negative_photos = {negatives[i]["path"] for i in used_negatives}
    pairs = dict(train=len(train), validation=len(val), negatives=len(negatives),
                 trained=len(used), negatives_trained=len(used_negatives))
    photos = dict(train=len(trained), train_ids=path_ids(trained), usable=len(usable), usable_ids=path_ids(usable),
                  negatives=len(negative_photos), negatives_ids=path_ids(negative_photos),
                  validation=len({r["path"] for r in val}))
    return pairs, photos


def fit(a, train, val, negatives=(), dataset=None):
    """Trains on the pairs `train` (and the clean `negatives`), choosing the epoch on the pairs `val`;
    writes best.pt and last.pt to a.out. Returns the model with the best weights, the result record and
    what scoring needs: (model, result, d, device, amp, chunks). `dataset` (rows -> a Dataset yielding
    what Pairs yields) replaces the windows of this run, for the control experiment (control.py)."""
    if a.threads:
        torch.set_num_threads(a.threads)
    os.makedirs(a.out, exist_ok=True)
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.manual_seed(a.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    amp = device.type == "cuda"

    def loader(part, shuffle, batch, drop_last=False):
        data = dataset(part) if dataset else Pairs(a.work, part, a.sca, a.color)
        return torch.utils.data.DataLoader(data, batch_size=batch,
                                           shuffle=shuffle, num_workers=a.workers, drop_last=drop_last,
                                           pin_memory=amp, persistent_workers=a.workers > 0)

    # Every epoch passes every training pair, the last batch smaller when the pairs do not fill it, so
    # that the photos a run reports are the photos it trained on (AUD-017-FUN005).
    train_loader, val_loader = loader(train, True, a.batch_pairs), loader(val, False, a.batch_pairs)
    if len(train_loader) == 0:
        raise ValueError("training has no pairs")
    # A quarter as many negatives as pairs per step, cycled in full batches.
    neg_batch = max(1, a.batch_pairs // 4)
    neg_loader = loader(list(negatives), True, neg_batch, drop_last=True) if len(negatives) >= neg_batch else None
    neg_iter = iter(neg_loader) if neg_loader else None
    model = make_model(a.model, a.pretrained, a.sca, a.stem_stride, a.color)
    origin, chain = None, []
    if a.pretrained and a.model != "srnet-jin" and not a.init:
        origin = pin_start(model, a.model, a.work)
    elif a.pretrained and not a.init:
        origin = dict(model=a.model, sha256=JIN_SHA256, source=JIN_SOURCE)
    if a.init:
        # A fine-tune carries its root's start and the checkpoints it descends from (AUD-009-DOC001).
        parent = os.path.join(os.path.dirname(a.init), "results.json")
        if os.path.basename(a.init) == "best.pt" and os.path.exists(parent):
            training_receipt(os.path.dirname(a.init))
        record = {}
        if os.path.exists(parent):
            with open(parent) as stream:
                record = json.load(stream)
        origin = record.get("start")
        with open(a.init, "rb") as f:
            chain = (record.get("init_chain") or []) + [dict(run=os.path.basename(os.path.dirname(a.init)),
                                                             best_sha256=hashlib.file_digest(f, "sha256").hexdigest())]
    if a.init:
        model.load_state_dict(torch.load(a.init, map_location="cpu"))
    model.to(device)
    model.train()  # a pretrained SRNet comes in evaluation mode
    if amp:
        model = model.to(memory_format=torch.channels_last)
    d = dct_matrix().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-2)
    print(f"device {device}, {len(train)} train, {len(val)} validation pairs, {len(negatives)} clean negatives",
          flush=True)
    processed_pairs = 0
    # The pairs and negatives the optimizer has used so far, and up to the chosen checkpoint (by index).
    seen, seen_negatives, chosen_seen = set(), set(), (set(), set())
    history, best, start, step = [], (None, 0), time.time(), 0
    # chunks: always 1, since no batch is split, in training or in scoring; the pilot records it as such
    # (AUD-017-DOC001).
    lr, since_best, chunks, stopped = a.lr, 0, 1, "max epochs"

    def next_negatives():
        nonlocal neg_iter
        try:
            return next(neg_iter)
        except StopIteration:
            neg_iter = iter(neg_loader)
            return next(neg_iter)

    def train_step(x, y, xn):
        total_weight = x.shape[0] + (NEGATIVE_WEIGHT * xn.shape[0] if xn is not None else 0)
        opt.zero_grad(set_to_none=True)
        loss = F.cross_entropy(model(x), y, reduction="sum") / total_weight
        loss.backward()
        total = loss.item()
        if xn is not None:
            target = torch.zeros(xn.shape[0], dtype=torch.long, device=device)
            loss = NEGATIVE_WEIGHT * F.cross_entropy(model(xn), target, reduction="sum") / total_weight
            loss.backward()
            total += loss.item()
        opt.step()
        return total

    def crop(x, r0, c0):
        return x[:, :, r0:r0 + a.crop, c0:c0 + a.crop] if a.crop else x

    for epoch in range(1, a.epochs + 1):
        losses = []
        for cover, stego, qt, p, chroma, index in train_loader:
            b = cover.shape[0]
            x = inputs(cover, stego, qt, p, chroma, d, device, a.sca, a.color)
            x = augment(x, [random.randrange(4) for _ in range(b)], [random.random() < 0.5 for _ in range(b)])
            r0 = random.randrange(0, SIDE * 8 - a.crop + 1, 8) if a.crop else 0
            c0 = random.randrange(0, SIDE * 8 - a.crop + 1, 8) if a.crop else 0
            x = crop(x, r0, c0)
            xn, negative_index = None, None
            if neg_iter is not None:
                ncover, _, nqt, np_, nchroma, negative_index = next_negatives()
                xn = inputs(ncover, ncover, nqt, np_, nchroma, d, device, a.sca, a.color)[: ncover.shape[0]]
                n = ncover.shape[0]
                xn = augment(torch.cat([xn, xn]), [random.randrange(4) for _ in range(n)],
                             [random.random() < 0.5 for _ in range(n)])[:n]
                xn = crop(xn, r0, c0)
            if amp:
                x = x.contiguous(memory_format=torch.channels_last)
                xn = xn.contiguous(memory_format=torch.channels_last) if xn is not None else None
            y = torch.cat([torch.zeros(b), torch.ones(b)]).long().to(device)
            step += 1
            for group in opt.param_groups:  # linear warm-up, then the current rate
                group["lr"] = lr * min(1.0, step / max(1, a.warmup_steps))
            losses.append(train_step(x, y, xn))
            if not np.isfinite(losses[-1]):
                sys.exit(f"non-finite training loss at epoch {epoch}, step {step}: the run stops (AUD-009-FUN001)")
            processed_pairs += b
            seen.update(int(i) for i in index)
            if negative_index is not None:
                seen_negatives.update(int(i) for i in negative_index)
            if step % 200 == 0:  # proof of work for the outer watchdog (watch.sh, supervised)
                tick(step, None, f"training steps (epoch {epoch})")
                print(json.dumps(dict(epoch=epoch, step=step, loss=round(float(np.mean(losses[-200:])), 5),
                                      minutes=round((time.time() - start) / 60, 1))), flush=True)
            if a.max_minutes and time.time() - start > a.max_minutes * 60:
                stopped = "time guard"
                break
        cs, ss, _ = scores_of(model, val_loader, d, device, amp, a.sca, a.color, chunks)
        tick(step, None, f"epoch {epoch} validated")
        pe, auc = pe_auc(np.concatenate([cs, ss]), np.concatenate([np.zeros(len(cs)), np.ones(len(ss))]))
        tpr1 = caught_at(cs, ss, 0.01)
        # The measure to maximise: minus P_E, or the share caught at 1 % false alarms.
        measure = -pe if a.metric == "pe" else tpr1
        entry = dict(epoch=epoch, loss=float(np.mean(losses)) if losses else None, val_pe=pe, val_auc=auc,
                     val_tpr1=tpr1, lr=lr, minutes=round((time.time() - start) / 60, 1),
                     peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2) if amp else None, chunks=chunks)
        history.append(entry)
        print(json.dumps(entry), flush=True)
        if best[0] is None or measure > best[0] + 1e-4:
            best, since_best = (measure, epoch), 0
            chosen_seen = (set(seen), set(seen_negatives))
            torch.save(model.state_dict(), os.path.join(a.out, "best.pt"))
        else:
            since_best += 1
            if since_best % a.plateau == 0:
                lr /= 2
        torch.save(model.state_dict(), os.path.join(a.out, "last.pt"))
        if stopped == "time guard":
            break
        if since_best >= a.patience:
            stopped = "converged"
            break
    best_entry = history[best[1] - 1]
    pairs, photos = training_support(train, val, negatives, *chosen_seen)
    result = dict(precision="fp32", tf32=False, args=vars(a), best_epoch=best[1], val_pe=best_entry["val_pe"], val_tpr1=best_entry["val_tpr1"],
                  metric=a.metric, epochs_run=len(history), stopped=stopped, start=origin, init_chain=chain,
                  determinism=determinism(a, device),
                  optimizer_steps=step, processed_pairs=processed_pairs, elapsed_seconds=time.time() - start,
                  # Protocol 3.3, section 8.1: a run that ended without a plateau is "inconclusive".
                  plateau_reached=stopped == "converged", stopped_by_budget=stopped == "time guard",
                  history=history, pairs=pairs, photos=photos)
    model.load_state_dict(torch.load(os.path.join(a.out, "best.pt"), map_location=device))
    return model, result, d, device, amp, chunks


def window_hashes(work, rows, color, sca):
    """Verify and identify the generated arrays used by the selected pairs."""
    hashes = {}
    for row in rows:
        key = row["key"]
        models = [(row["variant"], row.get("arrays_sha256"))]
        if row.get("base"):
            models.append((row["base"], row.get("base_arrays_sha256")))
        for variant, expected in models:
            if window_hash(work, variant, key, hashes) != expected:
                raise ValueError(f"{variant} / {key}: window differs from its generation receipt")
        if sca:
            path = os.path.join("tiles", key + ".p.npy")
            if path not in hashes:
                from seal import digest_of
                hashes[path] = digest_of(os.path.join(work, "windows", path))
            if hashes[path] != row.get("map_sha256"):
                raise ValueError(f"{key}: selection map differs from its generation receipt")
    return hashes


def main():
    ap = argparse.ArgumentParser()
    add_training_args(ap)
    ap.add_argument("--variants", required=True)
    # Random windows too, so that the network also sees smooth and ordinary areas of covers (those
    # holding at least one change; the pairs stay cover/stego).
    ap.add_argument("--kinds", default="oracle,estimated,random")
    ap.add_argument("--base", default="", help="null test of mode 2: the variant whose windows form the clean "
                    "half of every pair (the decoy with coins; --variants is then its hidden-record twin)")
    ap.add_argument("--bands", default="", help="comma-separated quality bands; all when empty")
    ap.add_argument("--train-photos", type=int, default=0,
                    help="the learning-curve run: train on the first N photos of the training part in hash "
                         "order (a nested part of the common list); 0: all of them")
    ap.add_argument("--identity", action="store_true",
                    help="print the identity of the training photos these arguments select, then stop")
    a = ap.parse_args()
    # The parts are the census's: a run whose partition settings differ from those the census was cut with
    # would choose its epoch on other photos (AUD-020-FUN008).
    recorded = os.path.join(a.work, "census-partition.json")
    if os.path.isfile(recorded):
        with open(recorded) as stream:
            if json.load(stream) != partition_settings():
                sys.exit(f"the partition settings of this process differ from the census's ({recorded})")
    variants = a.variants.split(",")
    bands = set(a.bands.split(",")) if a.bands else set()
    rows = load_rows(a.work, variants, set(a.kinds.split(",")), bands, base=a.base or None, color=a.color)
    train = [r for r in rows if not is_val(r["device"])]
    # Half A of the validation devices chooses the epoch; half B is kept for the thresholds.
    val = [r for r in rows if is_val(r["device"]) and val_half(r["device"]) == "A"]
    negatives = [r for r in load_negatives(a.work, variants, bands) if not is_val(r["device"])] \
        if a.clean_negatives else []
    subset = {}
    if a.train_photos:
        # The first N photos of the training list as the census assigned it, before any stego: a
        # photo the writer refused stays missing instead of being replaced by the next one, so that
        # the curve's lists are nested and the same for every seed, rung and family.
        with open(os.path.join(a.work, "census.csv"), newline="") as stream:
            census = list(csv.DictReader(stream))
        keep = set(common_training(census, a.train_photos))
        train = [r for r in train if r["path"] in keep]
        negatives = [r for r in negatives if r["path"] in keep]
        subset = dict(assigned_photos=len(keep), usable_photos=len({r["path"] for r in train}))
        print(f"training list: the first {len(keep)} assigned photos, {subset['usable_photos']} of them with "
              f"windows", flush=True)
    if a.limit:
        train, val, negatives = train[: a.limit], val[: a.limit], negatives[: a.limit]
    # What a run is fitted on, recorded with it: gpu_stage.sh reuses a finished run only for the same
    # inputs (AUD-001-BLD002). Every window of training, the clean negatives and the half-A windows that
    # choose the epoch, and the checkpoint it starts from (--init), whose rebuild trains it again.
    photos = sorted({r["path"] for r in train})

    def manifest(rows):
        return sorted(f"{r['variant']}|{r.get('base', '')}|{r['key']}|{r['path']}" for r in rows)

    if a.init:
        if os.path.exists(a.init):
            with open(a.init, "rb") as stream:
                init = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            init = "missing"
    else:
        init = None
    # The recipe too (epochs, batch, learning rate, model...): every argument but where it runs and how fast.
    recipe = {k: v for k, v in sorted(vars(a).items()) if k not in ("work", "out", "workers", "threads", "max_minutes", "identity")}
    inputs = json.dumps(dict(train=manifest(train), negatives=manifest(negatives), validation=manifest(val), init=init,
                             window_sha256=window_hashes(a.work, train + negatives + val, a.color, a.sca),
                             recipe=recipe, dependencies=os.environ.get("STEGO_PYTHON_LOCK_SHA256", ""),
                             pretrained_sha256=os.environ.get("STEGO_IMAGENET_SHA256") if a.pretrained else None,
                             torch=str(torch.__version__)), sort_keys=True)
    identity = dict(photos=len(photos), pairs=len(train), negatives=len(negatives), validation=len(val), init=init,
                    sha256=hashlib.sha256(inputs.encode()).hexdigest())
    if a.identity:
        print(json.dumps(identity, sort_keys=True), flush=True)
        return
    if not train or not val:
        sys.exit(f"not enough pairs: {len(train)} train, {len(val)} validation")
    model, result, d, device, amp, chunks = fit(a, train, val, negatives)
    result["training_identity"] = identity
    # Informativeness on half A with the best weights (the protocol's criterion); no test data here.
    val_loader = torch.utils.data.DataLoader(Pairs(a.work, val, a.sca, a.color), batch_size=a.batch_pairs,
                                             num_workers=a.workers)
    cs, ss, order = scores_of(model, val_loader, d, device, amp, a.sca, a.color, chunks)
    result.update(subset)
    # The partition the run cut its training and validation photos with (AUD-020-FUN008).
    result["partition"] = partition_settings()
    result["half_a"] = informativeness(cs, ss, np.array([val[i]["device"] for i in order]))
    # The scores of the half-A pairs, so that two runs can be compared pair by pair (curve.py).
    np.savez(os.path.join(a.out, "half_a_scores.npz"), cover=np.asarray(cs), stego=np.asarray(ss),
             key=np.array([val[i]["variant"] + "|" + val[i]["key"] for i in order]),
             device=np.array([val[i]["device"] for i in order]))
    # The lists themselves, beside the hash that names them: its SHA-256 uncompressed is identity["sha256"].
    import gzip
    with gzip.GzipFile(os.path.join(a.out, "inputs.json.gz.part"), "wb", mtime=0) as listed:
        listed.write(inputs.encode())
    os.replace(os.path.join(a.out, "inputs.json.gz.part"), os.path.join(a.out, "inputs.json.gz"))
    with open(os.path.join(a.out, "results.json.part"), "w") as completed:
        json.dump(result, completed, indent=1)
    os.replace(os.path.join(a.out, "results.json.part"), os.path.join(a.out, "results.json"))
    with open(os.path.join(a.out, "checkpoints.sha256.part"), "w") as manifest:
        for filename in TRAINING_FILES:
            with open(os.path.join(a.out, filename), "rb") as artifact:
                digest = hashlib.file_digest(artifact, "sha256").hexdigest()
            print(f"{digest}  {filename}", file=manifest)
    os.replace(os.path.join(a.out, "checkpoints.sha256.part"), os.path.join(a.out, "checkpoints.sha256"))
    print(json.dumps({k: result[k] for k in result if k not in ("args", "history")}), flush=True)


if __name__ == "__main__":
    main()

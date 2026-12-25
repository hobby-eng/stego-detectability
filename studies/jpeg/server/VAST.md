# Running the JPEG study on Vast.ai


A result archive is checked against the `PACK-FILES.sha256` from the specific deployment that produced it. Set `EXPECTED_PACK_MANIFEST` to the local `*.tar.zst.files.sha256` sidecar and `EXPECTED_PACK_IDENTITY` to the separately recorded package identity. For a finalist or bracket deployment, build a complete new package with `MAIN_VARIANT_DIR`, `SCREEN_JMIPOD` and `SCREEN_SUMMARY` set. Keep the producer's manifest for each deployment, including a rebuild for an extended bracket.

Keep source disks and receipts during the study hold. The stage runner and transfer script reject managed execution before starting work. A compute deadline leaves storage and transfer charges open. The historical instructions below record the previous procedure. They require a verified whole-lifetime spending limit before use.

> [!IMPORTANT]
> This runbook records the Vast.ai procedure for protocol 3.9.
> The launch decision remains on hold. See the status in `studies/jpeg/README.md` in the source repository.

Vast.ai runs the experiment described in the [RunPod guide](RUNPOD.md). Both providers use the
same stage scripts. The `provider.sh` helper identifies the provider, reads available cores
and memory, and requests instance shutdown. This guide covers the Vast.ai workflow.

## Platform characteristics

- **Compute.** Every usable offer includes a GPU. The November 15 search returned
  `num_gpus=0` offers at $0.011/h with 256 cores, 0 GB of memory, and no open ports.
- **Storage.** Each instance has its own disk, sized at rental time. It cannot be resized
  in place. The main-stage search requests 2,000 GB.
- **Charges while stopped.** Stopping an instance ends compute charges. Disk charges
  continue until the instance is destroyed. At the observed rates a 2 TB disk cost
  $7–27 per stopped day, shown in the `$/day off` column.
- **GPU availability after stopping.** A stopped instance's GPUs return to the market.
  If another renter takes them, a restart may remain in `scheduling` while the disk
  persists. Before download and shutdown, `run_stage.sh` writes SHA-256 hashes for
  the disk files and records the directory, symlink, and permission inventory.
  `fetch_results.sh vast:ID` copies the manifest hashes to
  `vast-manifests/ID.info`. They can be used to verify a disk transfer if the
  original instance cannot restart.
- **Failure and shutdown.** A stage failure prevents the next stage from starting.
  In that case `run_stage.sh` requests shutdown even with `STOP_WHEN_DONE=0`.
  The request goes to the Vast API with curl, nothing is installed for it, and
  the instance's own key reaches curl on its standard input, never on a command
  line or in a file. It counts as accepted only when the reply says
  `"success": true`. The local observer verifies that the provider
  subsequently reports the instance stopped.
- **Transfer charges.** Hosts charge for traffic, shown in the `in $/GB` and
  `out $/GB` columns. The corpus is about 79 GB. Result archives are smaller.
  Transfers are free only within one machine or one local network.
- **Container image.** Image digest `sha256:924707fa828f821c9a82d987b405675df6369eee5ce368aece6757b025ffcde5` pins the PyTorch 2.15 build used to
  match the laptop checks, with CUDA 13.2 and cuDNN 9. The offer search
  requires a driver compatible with CUDA 13.2 or later. The stages install
  the compiler, Rust, and `zstd`.
- **CPU allocation.** The stages use the container's cgroup limits for cores
  and memory. The number reported by `nproc` can reflect the host.

## Local preparation

Run the local commands from the root of the research checkout.

1. The original setup used Vast CLI 1.11.0 through pipx, with the account
   key in `~/.config/vastai/vast_api_key`. To reproduce that setup:

   ```bash
   pipx install vastai==1.11.0
   ```

   ```bash
   vastai set api-key API_KEY
   ```

2. Generate an SSH key and add the contents of `~/.ssh/vast.pub` under
   **Console → Account → SSH Keys**.

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/vast -C vast
   ```

3. Build the archive using the packaging prerequisites in `studies/jpeg/README.md`.

   ```bash
   bash studies/jpeg/server/pack.sh
   ```

Each restart can change the instance's SSH address. The fetcher and observer
look it up when passed `vast:ID`. For direct SSH or SCP, resolve the current
address with the following helper after setting `id`:

```bash
source studies/jpeg/server/vast_address.sh
read -r host port < <(vast_address "$id") && ssh -i ~/.ssh/vast -o IdentitiesOnly=yes -p "$port" "root@$host"
```

## Selecting an instance

```bash
bash studies/jpeg/server/vast_offers.sh one
```

The read-only search uses four GPUs with at least 24 GB each, 128 cores,
256 GB of memory, 2 TB of disk, reliability above 0.98, and open ports.
It sorts offers by price and prints a rental command. The `$/h` column
includes storage. The `days` filter requires at least 14 days of availability.
At the end of the rental window, the instance and disk are removed. Override
the search with `GPUS`, `GPU_RAM`, `CORES`, `MEMORY`, `DISK`, `MIN_DAYS`,
or `MORE` for additional `vastai search offers` conditions.

Snapshot from November 15 at 20:55 UTC, with 2 TB of disk:

| Instance | USD/h | USD/GPU-hour | USD/stopped day | Location |
| --- | ---: | ---: | ---: | --- |
| 4 × RTX PRO 4000 24 GB, 128 cores | 2.23 | 0.56 | 17.8 | Indiana |
| 4 × RTX 4090, 256 cores, 1 TB memory | 3.22 | 0.81 | 13.3 | Norway |
| 8 × RTX 3090, 256 cores | 4.10 | 0.51 | 26.7 | Oregon |
| 4 × RTX 5090, 192 cores | 5.67 | 1.42 | 17.8 | Hungary |

The repository's run plan, `studies/jpeg/RUN.md`, estimates 360–480 GPU-hours on RTX PRO 4500-class
hardware for stage 6. If RTX 4090 throughput is no higher, four cards at
80% utilization would take 112–150 hours, or $360–480 for that stage.
Including a roughly ten-hour screening pilot raises the upper estimate
to $515 before CPU stages, storage, and traffic. The $500 limit is therefore
unverified. Record epoch time, memory, and batch size in `pilot.json` and
recalculate the full estimate before the main stage. The main stage also
reads that file.

The rental command printed by the search takes the selected offer number
and returns `new_contract`, the instance ID:

```bash
vastai create instance OFFER_ID --image pytorch/pytorch:2.15.0-cuda13.2-cudnn9-runtime@sha256:924707fa828f821c9a82d987b405675df6369eee5ce368aece6757b025ffcde5 --disk 2000 --ssh --direct --cancel-unavail --label real-stego-one --onstart-cmd 'mkdir -p /workspace'
```

Billing starts at creation. `vastai show instance ID` reports `running`
when the instance is ready.

When checking a result archive, supply its expected screening role and the package identity recorded before the run. Set `EXPECTED_PACK_IDENTITY` and `EXPECTED_PACK_MANIFEST` for the fetcher. For confirmations also supply the independently recorded development seal as `EXPECTED_DEV_SEAL`. For CPU screening set `EXPECT_SCREEN_ROLE=cpu`. Historical archives without a publication generation can be checked locally with `science_index.py` and explicit expectations. They cannot acknowledge a new stage.

## Local package rehearsal

The deployment package includes `rehearsal-kit/local_smoke.py`. Run it in the offline analysis environment with a built `stego-lab`, a new local scratch directory and, to evaluate DCTR/SCA-DCTR, the built `sca_dctr` example.

```bash
python3 -I rehearsal-kit/local_smoke.py --lab /path/to/stego-lab \
  --sca-tool /path/to/sca_dctr --work /path/to/new-synthetic-work
```

The rehearsal generates its own JPEGs and manifests and runs the pipeline's Python steps on them: the census is written by the script and its variants are made for the smoke (the production declaration check refuses them). It does not run `run_stage.sh`, the stage scripts, `watch.sh` or `pack.sh`, so the orchestration, CUDA, the provider lifecycle and scientific eligibility need separate validation (AUD-020-ARC005).

## One instance for all stages

This workflow keeps the data on one disk. When the instance is stopped,
only storage charges continue.

### Unattended download

After starting a stage with an archive, start the local fetcher. It waits for
the archive, downloads and verifies it, and sends the acknowledgement.
It retries every five minutes for up to 48 hours. Keep the laptop online
during that interval. The stage/archive pairs are `screen_gpu screen`,
`screen_followup screen`, `gpu_stage full`, `gpu_stage-bracket full`, and
`confirm confirm`.

```bash
mkdir -p .local/logs
nohup bash studies/jpeg/server/fetch_loop.sh gpu_stage full vast:ID > .local/logs/fetch-gpu_stage.log 2>&1 &
```

The current fetcher verifies the archive before acknowledging it. Set `EXPECTED_PACK_IDENTITY` and `EXPECTED_PACK_MANIFEST` from the archived deployment. For confirmation also set `EXPECTED_DEV_SEAL` to the independently recorded seal. Regenerate the reports from the verified download using the [run plan](../RUN.md). Keep the source disk until independently required evidence is accounted for.

1. Upload the archive using the current address from `vast_address "$id"`.

   ```bash
   scp -P PORT -i ~/.ssh/vast -o IdentitiesOnly=yes studies/jpeg/real-stego-pack.tar.zst root@HOST:/workspace/
   ```

2. Run the CPU screening and single-GPU pilot in sequence on the instance.
   The first stage passes its outputs directly to the second stage, without a
   download or shutdown between them. Before the start, unpack the archive, make
   the wheelhouse as the study's README describes under "Packaging the JPEG
   pipeline" and export `PYTHON_WHEELHOUSE`: a stage refuses to start without it.

   ```bash
   cd /workspace && (command -v zstd || (apt-get update && apt-get install -y zstd)) && tar --zstd -xf real-stego-pack.tar.zst && cd real-stego-pack && nohup bash -c 'STAGE=screen STOP_WHEN_DONE=0 bash run_stage.sh screen_stage - cpu_stage.sh > /workspace/screen_stage.log 2>&1 && bash run_stage.sh screen_gpu screen screen_gpu.sh > /workspace/screen_gpu.log 2>&1' > /dev/null 2>&1 &
   ```

   At the end of `screen_gpu.log`, the `screen` archive is ready and the
   instance waits up to three hours for download.

   ```bash
   bash studies/jpeg/server/fetch_results.sh vast:ID screen
   ```

   The CPU stage leaves the instance running for the GPU stage. The final GPU stage uses the default stop policy and requests a stop after the archive handoff. Check provider status for the actual stop.

3. Generate the J-MiPOD follow-up manifest described in step 9 of the RunPod guide. Build the complete deployment again with `SCREEN_JMIPOD`, upload it to a fresh directory and use its recorded package identity. The study uses the pinned product writer's STC height of 10 and 128-bit segments.

4. For the main stage, upload and unpack the main-stage archive in a fresh
   deployment directory on the same data volume. Its `exposed.json` must match the screening archive's list.
   The census stops if it differs. Run CPU and GPU stages in sequence:

   ```bash
   mkdir /workspace/main-deploy
   tar --zstd -xf /workspace/real-stego-pack.tar.zst -C /workspace/main-deploy
   cd /workspace/main-deploy/real-stego-pack && nohup bash -c 'DCTR_TRAIN_PHOTOS=10000 STOP_WHEN_DONE=0 bash run_stage.sh main_stage - cpu_stage.sh > /workspace/main_stage.log 2>&1 && bash run_stage.sh gpu_stage full gpu_stage.sh > /workspace/gpu_stage.log 2>&1' > /dev/null 2>&1 &
   ```

   The completion marker is `TRAINING, WHOLE-PHOTO SCORING AND THE DEVELOPMENT ANALYSIS DONE`.
   Fetch the `full` archive.

5. If the bracket needs more rungs (RunPod guide, step 12), rebuild with `MAIN_VARIANT_DIR`, `SCREEN_JMIPOD` and `SCREEN_SUMMARY` set; `MAIN_VARIANT_DIR` holds the `requests/` folder that `bracket.py` writes. Use the newly recorded package identity and unpack into an empty deployment directory. Run its scripts on the same data volume:

   ```bash
   mkdir /workspace/bracket-deploy
   tar --zstd -xf /workspace/real-stego-pack.tar.zst -C /workspace/bracket-deploy
   cd /workspace/bracket-deploy/real-stego-pack && nohup bash -c 'STOP_WHEN_DONE=0 bash run_stage.sh main_stage-bracket - cpu_stage.sh > /workspace/main_stage-bracket.log 2>&1 && bash run_stage.sh gpu_stage-bracket full gpu_stage.sh > /workspace/gpu_stage-bracket.log 2>&1' > /dev/null 2>&1 &
   ```

6. Record the development decision and authorize access to the held-out test
   as in step 13 of the RunPod guide. Create `/workspace/RECORDED-dev` on
   this instance.

7. Set `FINAL_DEPLOYMENT` to the directory of the deployment that produced the recorded development seal. Run both confirmation halves on the instance.

   ```bash
   cd "$FINAL_DEPLOYMENT/real-stego-pack" && nohup bash run_stage.sh confirm confirm confirm_stage.sh > /workspace/confirm.log 2>&1 &
   ```

   Wait for `CONFIRMATION DONE`, then fetch the `confirm` archive. Verify the
   downloaded results. The source disk stays attached during the study hold.

### Recovering a stopped disk

If an instance remains in `scheduling` because the host's GPUs are occupied,
rent another instance with `vast_offers.sh one`. Transfer the stopped disk
without starting the source:

```bash
STOPPED_SOURCE=1 bash studies/jpeg/server/vast_transfer.sh SOURCE_ID DESTINATION_ID
```

The script fetches `MANIFEST.info` from the stopped disk and checks the
current archive state. If the local record is missing or stale, verification
requires the manifest written by the completed stage. When set,
`EXPECT_MANIFEST` must match its fingerprints. The script skips verification if the provider reports a failed copy. Resume only after the local transfer receipt identifies both instances and the verified inventory. Cross-host transfers are billed at the hosts' traffic rates.
Keep the source if verification times out or the current manifest is absent.

## Two instances

If one suitable instance is unavailable, use instance C for CPU stages
(`vast_offers.sh cpu`, at least 128 cores and any GPU) and instance G for GPU
stages (`vast_offers.sh gpu`, four cards). Use the same container image on
both so the binaries built on C can run on G. Transfers within the same host
and local network are free.

The local `vast_transfer.sh` wrapper invokes `vastai copy` (rsync). It checks
every file's SHA-256, directory, symlink, and permission against the source
inventory and verifies that the source did not change during the transfer.
The laptop then receives `vast-manifests/SRC-to-DST.verified` with instance
IDs and hashes. If a request is interrupted, check the provider's operation
status before retrying. The wrapper starts a stopped source for the ordinary
copy and stops it again after verification.

```bash
bash studies/jpeg/server/vast_transfer.sh SOURCE_ID DESTINATION_ID
```

- Screening: run `screen_stage` on C with archive `screen` in place of the
  `-` argument in step 2, transfer C to G, run `screen_gpu` on G, transfer
  G to C, then run the follow-up on C.
- Main stage: run `main_stage` on C, transfer C to G, then run `gpu_stage`
  on G. For a bracket extension, transfer G to C, run the CPU bracket, transfer
  C to G, then run the GPU bracket.
- Confirmation: run `PART=gpu DONE_CODES="0 8"` on G. It exits 8 with
  `this half … is done`. Transfer G to C and run `PART=cpu DONE_CODES="0 8"`
  on C to decide the result. See RunPod guide step 14 for the commands. Run
  the halves in sequence because the decision lock only covers one disk.

A destination can contain old entries that were removed on the source.
The transfer reports `differs: < …` and withholds the receipt. After
checking the direction and confirming the entries are stale, repeat with
`PRUNE=1`. This deletes the listed destination entries. Reversing the
transfer direction could delete fresh results.

Retain the source instance and its disk during the current hold. Transfer and download receipts are required evidence for any future removal decision.

## Observer

In `pods.txt`, enter each Vast instance as
`NAME vast:ID - [STAGE_NAME [RUN_ID [DEADLINE]]]`. The third field is always the
hyphen, and a stage or run ID left out before a deadline is a hyphen too. The
stage and the run ID work as in the [RunPod guide](RUNPOD.md). `DEADLINE`, a UTC
epoch of ten digits, authorizes the observer to stop the instance at that time,
for example `gpu vast:1234567 - gpu_stage - 1798761600`. The observer
checks the provider's current record on every poll because `vastai ssh-url`
can return a cached address after restart. The default key is `~/.ssh/vast`.
Provider-confirmed stopped instances are reported as `stopped`; a running
instance that has passed its shutdown deadline triggers an alert.

```bash
bash studies/jpeg/server/watch_pods.sh pods.txt
```

## Troubleshooting

- `TRANSFER NOT VERIFIED` means the manifest or inventory differs. Keep the
  source and inspect the `differs:` lines. Retrying lets rsync send missing
  data. Keep those lines for diagnosis if verification still fails.
- `files on … changed while they were copied` means the source was still
  being written. Wait for writes to finish and retry.
- `a stage is still at work on …` means work is in progress. Wait for the
  source stage to finish.
- `the source … could not be started; STOPPED_SOURCE=1 …` indicates occupied
  host GPUs. Wait and retry, or use the stopped-disk transfer above.
- When the inventory cannot fit on disk, the instance frees the reserved
  512 KiB and writes a compact receipt. The destination recomputes the
  content and inventory hashes. This mode requires a clean destination disk.
- If disk damage prevents even a compact receipt, preserve the source.
  If it becomes readable, copy and verify it before deletion. The local
  `SRC-to-DST.verified` receipt requires successful verification.
- `THE BRACKET IS OPEN` means development requires additional rungs. The
  held-out test stays sealed until the bracket is complete.
- `COULD NOT STOP THE POD: stop it in the Vast.ai console` means the
  instance could not stop itself. Stop it under **Instances → Stop** to
  end the compute charges.

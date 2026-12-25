# Running the whole-photo JPEG study on RunPod


A result archive is checked against the `PACK-FILES.sha256` from the specific deployment that produced it. Set `EXPECTED_PACK_MANIFEST` to the local `*.tar.zst.files.sha256` sidecar and `EXPECTED_PACK_IDENTITY` to the separately recorded package identity. For a finalist or bracket deployment, build a complete new package with `MAIN_VARIANT_DIR`, `SCREEN_JMIPOD` and `SCREEN_SUMMARY` set. The historical command examples below include mutable file overlays and do not describe the current package-verified launch path.

> [!IMPORTANT]
> This runbook records the RunPod procedure for protocol 3.9.
> The launch decision remains on hold. See the status in `studies/jpeg/README.md` in the source repository.

The [Vast.ai guide](VAST.md) describes the same stages on a single instance
or two instances with verified disk transfers. This runbook records the
legacy pipeline. The scientific design is in `studies/jpeg/PROTOCOL.md` in the source repository.

The historical plan used a $500 spending ceiling including storage. The current tools hold managed execution pending an enforced lifetime limit. The source roster defers BOSSbase and BOWS2. Use the synthetic local rehearsal without these datasets.

When checking a retained result archive, supply its expected screening role and, for confirmation, the seal SHA-256 from the independent record. For downloaded confirmations set `EXPECTED_DEV_SEAL`. For CPU screening set `EXPECT_SCREEN_ROLE=cpu`. Historical archives without a publication generation can be checked locally with `science_index.py` and explicit expectations. They cannot acknowledge a new stage.

## Resource plan

The November 15, 2026 plan uses two cpu5c pods, each with 32 vCPUs and
64 GB of memory. Together they provide 64 vCPUs at $2.24/h. The first pod
(`SHARD=0/2`) prepares the inputs. The second (`SHARD=1/2`) joins to write
its share. Four such pods can provide 128 vCPUs. Use the same shard
denominator on all pods.

Mount a standard 1 TB Network Volume in EU-RO-1 on every CPU and GPU pod.
The volume persists after the pods are removed. Keep checkpoints and verified
archives under `/workspace`. Run the screening pilot on one GPU. The main
series considered two RTX 5090s in one pod. At the time of the Secure Cloud
quotation, availability for two cards was LOW ($2.78/h) and for four cards
NONE. Measure the cost of a completed epoch and verify availability and
corpus completeness before renting. Later resource figures in this runbook
come from the earlier planning estimate.

The protocol 3.5 snapshot described about 21,000 public phone and camera photos. The current package uses the pinned `stego-lab` and generates both synthetic payloads and synthetic keys. The previous provider procedures below document the historical deployment.

The stages are CPU candidate screening, single-network GPU ranking, a J-MiPOD
follow-up, main CPU preparation, main GPU analysis, optional bracket
extension, and confirmation with a single opening of the held-out test. Main
CPU preparation writes finalist stego files, builds windows and the control
data, trains and scores D and E, and runs targeted tests. Main GPU analysis
covers B and C, the learning curve, convolutional null test, external control,
whole-photo scoring, and development analysis. Between stages, build a new
archive where the procedure calls for it.

## Candidate screening

Evaluate 25 writing profiles (22 maximum-capacity and three with a decoy)
at 0.02, 0.05, 0.1, and 0.2 bits per nonzero coefficient. Use up to 2,000
photos after the common training list. If fewer are available, use the
remaining photos without overlap. DCTR with a Kodovský ensemble and changes
in coefficient counts inform the choice of finalists. Screening also runs
the deniability null test for the decoy mode.

Laptop measurements put the screening work at about 900–1,200 CPU-hours,
including the null test at 0.05 on all screening photos, or $32–45 plus disk.
All pods write stego files. The first pod alone computes the features and
ensembles afterwards. The earlier estimate of 14–19 elapsed hours assumes
almost all work is writing. Use the first pod's log to estimate the actual
split. Change lists occupy about 100–130 GB; they stay on the volume after
feature extraction, and the result archive names their hashes (`CHANGES=1`
packs them too).

### Steps

1. **Screening budget.** The initial estimate is about $60 including disk
   and 10–20 hours on one GPU. Billing covers the time pods are allocated.
   Remove helper pods promptly when they report `shard i/N done`. Monitor
   availability of funds if the first pod's features and ensembles take
   longer than estimated.

2. **SSH key.** Generate a key if needed and add `~/.ssh/runpod.pub` under
   **Settings → SSH Public Keys**.

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/runpod -C runpod
   ```

3. **Archive.** First pin the Flickr originals, because the package carries
   the photo lists: on the computer that holds them, run
   `flickr_originals.py --originals ORIGINALS --stage STAGE` and commit the
   Flickr list and `source-roster.json` it updates. Then, from the repository
   root, build the package using the packaging prerequisites in
   `studies/jpeg/README.md`. Rebuild it if the scripts or lists change before
   the run.

   ```bash
   bash studies/jpeg/server/pack.sh
   ```

4. **Network volume.** Under **Storage → Network Volumes → New**, create
   a 1 TB volume in EU-RO-1. The volume can grow but cannot shrink.

5. **First pod.** Deploy a CPU pod in EU-RO-1 using cpu5c with 32 vCPUs,
   SSH access, the volume, and a RunPod PyTorch template or another with
   Ubuntu and Python 3. The connection command has the form
   `ssh root@IP -p PORT -i ~/.ssh/runpod`. Add `-o IdentitiesOnly=yes`
   so the SSH client does not exhaust the server's attempt limit with keys
   from the local agent before offering the right key. Upload the archive:

   ```bash
   scp -P PORT -i ~/.ssh/runpod -o IdentitiesOnly=yes studies/jpeg/real-stego-pack.tar.zst root@IP:/workspace/
   ```

   Copy the Flickr originals onto the volume as well, from the computer
   that holds the folder `flickr_originals.py --stage` filled in step 3
   (STAGE below). The fetcher only checks these files; a missing or changed
   one fails as `not-uploaded`.

   ```bash
   tar -C STAGE -cf - flickr | ssh -p PORT -i ~/.ssh/runpod -o IdentitiesOnly=yes root@IP 'mkdir -p /workspace/photos && tar -C /workspace/photos -xf -'
   ```

   On the pod, unpack the archive, make the wheelhouse as the study's README
   describes under "Packaging the JPEG pipeline" (its server lock needs
   Python 3.12) and export `PYTHON_WHEELHOUSE`: every stage refuses to start
   without it. Then start the stage:

   ```bash
   cd /workspace && (command -v zstd || (apt-get update && apt-get install -y zstd)) && tar --zstd -xf real-stego-pack.tar.zst && cd real-stego-pack && STAGE=screen SHARD=0/2 nohup bash run_stage.sh screen_stage screen cpu_stage.sh > /workspace/screen_stage.log 2>&1 &
   ```

   Follow progress with `tail -f /workspace/screen_stage.log`. Disconnecting
   leaves the job running. The first log line reports the visible vCPUs and
   memory. After the census, `parts: …` reports the split sizes.

6. **Second pod.** After the first pod logs `census: …`, start the helper
   on the same volume and in the same region, using the same image.
   Use a distinct shard number. Binaries built on the first pod may not run
   under a different image.

   ```bash
   cd /workspace/real-stego-pack && STAGE=screen SHARD=1/2 nohup bash run_stage.sh screen_stage-shard1 - cpu_stage.sh > /workspace/screen_stage-shard1.log 2>&1 &
   ```

   Remove the helper when it reports `shard i/2 done; this pod can be terminated`.
   The first pod picks up its results from the shared volume. If a helper
   fails to start within one hour after the first pod finishes its own shard,
   or shows no activity for 30 minutes, the first pod takes over and reports
   `this pod does that share now`. This extends the elapsed time.

7. **Finish CPU screening.** The first pod merges the journals, checks that
   the merged journal holds exactly the jobs one pod would have planned,
   computes features and screening scores, and packs the results. After
   `screening done`, fetch the archive from the laptop:

   ```bash
   EXPECT_SCREEN_ROLE=cpu bash studies/jpeg/server/fetch_results.sh IP PORT screen
   ```

   The fetcher verifies the SHA-256 of the archive and each file in it before
   reporting `saved in …`. Remove the CPU pods and retain the volume.

8. **Single-GPU pilot.** Allow 10–20 hours on one RTX PRO 4500 in EU-RO-1,
   using the same volume and the RunPod PyTorch image. This trains one
   network on a mixture of candidates, refines the finalist ranking, and
   measures throughput for the main-stage budget.

   ```bash
   cd /workspace/real-stego-pack && nohup bash run_stage.sh screen_gpu screen screen_gpu.sh > /workspace/screen_gpu.log 2>&1 &
   ```

   After `screening with the network ranking done`, fetch `screen` as
   in step 7. Remove the pod and retain the volume with the photos and census.

9. **J-MiPOD follow-up.** Generate `screen-jmipod.json` for the leading eligible mode-1 profiles. Include it in a fresh package with `SCREEN_JMIPOD` and record that package's identity. The follow-up keeps the product writer's STC height of 10 and 128-bit segments. The earlier sweep estimates describe the historical experiment. See the [run plan](../RUN.md) for the package handoffs.

## Main stage

Use the pinned writer's STC settings, generate the finalist manifests with `main_variants.py`, and record the new package identity. Increase
the Network Volume to 2 TB to retain the finalists' change lists through
the end of the run.

10. **CPU pods.** The earlier plan used 8–16 cpu5c pods with 16 vCPUs.
    Use the largest available pod for the first one, at least 32 vCPUs
    and 64 GB of memory. It alone builds windows, trains and scores D and
    E, and runs targeted tests after writing. Upload the main archive as
    in step 5 to replace the screening archive. On the first pod:

    ```bash
    cd /workspace && tar --zstd -xf real-stego-pack.tar.zst && cd real-stego-pack && DCTR_TRAIN_PHOTOS=10000 SHARD=0/8 nohup bash run_stage.sh main_stage - cpu_stage.sh > /workspace/main_stage.log 2>&1 &
    ```

    After `start: main stage` appears, start the helpers without unpacking
    over the running scripts:

    ```bash
    cd /workspace/real-stego-pack && SHARD=1/8 nohup bash run_stage.sh main_stage-shard1 - cpu_stage.sh > /workspace/main_stage-shard1.log 2>&1 &
    ```

    For eight pods, continue through `SHARD=7/8`, changing the stage and
    log names. Helpers report `waiting for the first pod's tools` until
    tooling and checks pass, and write only after the first pod starts
    writing. The absence of `STAGE=screen` selects the main stage.
    The first pod builds the legacy MnemoCode CLI (v0), writes stego files,
    processes the journals and windows, trains and scores D and E, runs
    targeted tests, and prepares the control data (about 3.5 GB from
    BOSSbase and BOWS2). At `CPU stage done`, the volume holds all outputs
    needed for the next stage. Remove the CPU pods.

11. **GPU stage.** Use the same volume and RunPod PyTorch image with four
    RTX PRO 4500s, or two under the smaller configuration.

    ```bash
    cd /workspace/real-stego-pack && nohup bash run_stage.sh gpu_stage full gpu_stage.sh > /workspace/gpu_stage.log 2>&1 &
    ```

    The stage trains B and C for all finalists, the learning curve, the
    null-test model, and the control models. It scores whole photos, runs
    the development analysis (`admit-dev.md`), packs the archive, and
    waits up to three hours for download before requesting shutdown.
    After `TRAINING, WHOLE-PHOTO SCORING AND THE DEVELOPMENT ANALYSIS DONE`:

    ```bash
    bash studies/jpeg/server/fetch_results.sh IP PORT full
    ```

    If the log reports `GPU STAGE INCOMPLETE: missing …`, rerun the same
    script. Completed work is reused.

12. **Bracket extension.** When development calls for intermediate rungs,
    use `bracket.py` to produce `variants.json` and `families.json`, with the
    `requests/` folder it writes beside them (the development records that
    asked for each added rung, named by their SHA-256). Use the main-stage
    scripts. Save all three for the current run under
    `.local/run-config/bracket/` and upload them to the unpacked directory;
    the CPU stage refuses an added rung whose record is missing or was not
    written on this volume:

    ```bash
    scp -r -P PORT -i ~/.ssh/runpod -o IdentitiesOnly=yes .local/run-config/bracket/variants.json .local/run-config/bracket/families.json .local/run-config/bracket/requests root@IP:/workspace/real-stego-pack/
    ```

    Use one CPU pod sized like the first pod in step 10, because D and E
    still require its memory. Reuse the unpacked scripts so the uploaded
    lists remain in place.

    ```bash
    cd /workspace/real-stego-pack && nohup bash run_stage.sh main_stage-bracket - cpu_stage.sh > /workspace/main_stage-bracket.log 2>&1 &
    ```

    After `CPU stage done`, use step 11's GPU procedure with the
    `gpu_stage-bracket` stage name and `/workspace/gpu_stage-bracket.log`.
    Both stages process only the additional rungs.

13. **Record the development seal.** Once the bracket closes, record the
    development result and SHA-256 of `dev-seal.json`. The seal identifies
    the development decision (`admit-dev.json`), families and variants,
    census, selected models and score rows used for threshold calibration.
    After authorizing the opening of the held-out test, write the verified
    hash on the volume:

    ```bash
    echo SHA256 > /workspace/RECORDED-dev
    ```

    Confirmation must see the expected hash and intact sealed inputs
    before it will read the held-out test.

14. **Confirmation.** Mount the volume on a CPU pod and a pod with
    one or two RTX PRO 4500s.

    ```bash
    cd /workspace/real-stego-pack && PART=gpu DONE_CODES="0 8" nohup bash run_stage.sh confirm_gpu confirm confirm_stage.sh > /workspace/confirm_gpu.log 2>&1 &
    ```

    ```bash
    cd /workspace/real-stego-pack && PART=cpu DONE_CODES="0 8" nohup bash run_stage.sh confirm_cpu confirm confirm_stage.sh > /workspace/confirm_cpu.log 2>&1 &
    ```

    The second pod to finish decides and packages the result. If both finish
    at once, the publication lock allows one to decide. The other reports
    `ANOTHER POD IS DECIDING` and exits. Fetch `confirm` after
    `CONFIRMATION DONE`. Stop the pods after download and retain the source volume
    only after verifying the complete archive.

15. **Report.** Run `final_report.py` on the downloaded directory from the
    laptop.

## Supervision and recovery

`run_stage.sh` retries transient errors up to `STAGE_TRIES` (3) times at
`RETRY_MINUTES` (10) intervals. Pending publication by another pod can wait
up to `PENDING_HOURS` (12 h). Exit 8 records completion of the first half of
confirmation. The second half decides. Exit 2 stops immediately for review
of the seal, protocol record, census, code, or dependencies. Stage state is
in `/workspace/status/NAME.json`. Each attempt reports completed and total
work units, the last completion time, and any declared wait deadline in
`/workspace/real-stego/progress/<attempt-id>/*.json`. The watchdog measures
completed work rather than log output. It stops an idle step after
`IDLE_MINUTES` (60), or a D/E ensemble after
`DE_TRAIN_IDLE_MINUTES` (720).

Start the observer on the laptop while the pods run:

```bash
bash studies/jpeg/server/watch_pods.sh pods.txt
```

Enter one pod per line as `NAME IP PORT [STAGE_NAME [RUN_ID [DEADLINE]]]`, with
`-` for a field left out before another one. The observer reads the deadline, a
UTC epoch of ten digits, from the sixth field only and only for a
[Vast instance](VAST.md#observer), which it then stops at that time. A line that
breaks this form raises an alert and is not polled. A list that cannot be read or
names no pod ends the start with exit code 2, and `ONCE=1`, which polls once,
also ends with 2 when it refused a line. Every five
minutes the observer polls the pods. It alerts once per event in the terminal,
in `alerts.log` beside `pods.txt`, and in a desktop notification. Events
include failure, no progress for `STALL_ALERT_MINUTES` (30) outside declared
waits, a missed wait deadline, and an unreachable pod for 15 minutes. If
defined, `ALERT_CMD` receives the alert text.

Specify the expected stage name, such as `gpu_stage` (at most 64 characters), in field four. This
detects a failed launch when the disk still contains earlier results. For
an intentional rerun under the same stage name, set a new `STAGE_RUN_ID`
and put the same value in field five so old state cannot mask the missing
run. The first-work deadline starts at attempt launch. A single SSH poll
has `SSH_POLL_SECONDS` (45 s); a notification command has
`NOTIFY_TIMEOUT_SECONDS` (5 s). The runner saves `.finalizing` after a stop
request. Restarting the same ID retries finalization without training again.
A reported `stop_failed` requires checking the provider console. Keep the
observer on an available computer.

A runner restart retains the retry count, initial wait time and next attempt
time. To reset the budget deliberately, stop the runner and remove only
`/workspace/status/NAME.attempts`; retain the lock files. Exit 8 means one
confirmation half has finished. Failures can yield
`results-confirm-diagnostics.tar`. A receipt for the final archive verifies
the recorded SHA-256 and development seal. The decision binds both in
`/workspace/results-confirm.complete`, with a copy in the working directory
as `confirm.complete`.

Both confirmation pods and the packer must use one source archive. Stop the
old processes before replacing scripts on the shared volume. Publication
uses `/workspace/results-confirm.publish.lock`. Verify that the filesystem
shares `flock` between distinct nodes. On the first node, run
`flock -x /workspace/confirm-lock-test sleep 60`. While it holds the lock,
run `flock -n -E 7 /workspace/confirm-lock-test true` on the second.
Check `echo $?` immediately. It should show 7 while the first lock is held
and 0 after it is released. If locking is local to each node, confirm on
one pod with `PART=all`. Keep the volume and mount settings used in the
locking check.

## Runtime parameters

- `JOBS` defaults to the pod's vCPU count, capped at one process per 2 GB
  of memory.
- `DCTR_TRAIN_PHOTOS` limits D/E training to the first images in the
  common list. The script defaults to 10,000 under the
  decision recorded on November 15, 2026, subject to its cost. Estimate
  training time from the screening ensemble records in
  `screen/summary.json` (`ensembles`, pair count and `train_seconds`).
  Compare 10,000 with 2,500 assuming one ensemble at a time on the first
  pod. Use 5,000 if the increase exceeds $30. Record the choice before
  launch. The work directory remembers the original count. A resumed stage
  uses that count when the setting is absent. An explicit mismatch stops
  with `JUDGES D AND E: the training photos of this work folder are …`.
  With `ALLOW_DCTR_TRAIN_CHANGE=1` the D/E features, ensembles and scores
  are rebuilt. The plan reserves enough memory for the widest subspace.
  At 2,500 photos this is about 12 GB per ensemble (two on a 32 GB pod,
  four on 64 GB). At 10,000 it is roughly 35 GB, requiring at least 48 GB
  per pod. A smaller pod fails preflight. These are estimates. Each ensemble
  records actual `peak_gb` and `widest_subspace`. If both are far below
  the estimate, adjust `DCTR_PLAN_SUBSPACE` for future scheduling without
  changing the result.
- `ALLOW_PARTIAL=1` permits continuation if more than 1% of photographs
  fail to download. By default the stage stops in this case because the
  census is constructed once.
- `START_GRACE_MINUTES` (60) is the wait for a helper to start before the
  first pod takes over. `HELPER_SILENT_MINUTES` (30) is the limit on a
  silent helper's progress. `HELPER_WAIT_HOURS` (12) is how long helpers
  wait for tools, census and authorization from the first pod.
- `FETCH_IDLE_MINUTES` (45) stops a download pass in which no photo has
  finished for that long, and `FETCH_HOURS` (24) limits a whole pass.
- `IDLE_MINUTES` (60) sets the completed-work timeout for long steps such
  as training, scoring, features and windows. The corresponding
  overrides are `DE_TRAIN_IDLE_MINUTES` (720) for D/E,
  `ENSEMBLE_IDLE_MINUTES` (240) for screening ensembles, and
  `CONTROL_IDLE_MINUTES` (120) for the control.
- `SETUP_MINUTES` (120) is the combined budget of all installation and
  tool builds in one invocation, including pip, apt and Rust. Typical setup
  took 15–25 minutes.
- A single-pod run can use `STAGE=screen bash cpu_stage.sh` without
  `SHARD`. The earlier estimate was four times longer.

## Troubleshooting

Most steps resume with the same command. Start from
`cd /workspace/real-stego-pack && …` and reuse the unpacked files. Other
pods may be running scripts from that directory.

- `stego: jobs lost on run N, running again with K processes`: a worker
  was killed externally, often under memory pressure. Lost jobs retry
  automatically with fewer workers.
- `count changed PATH …`, `N jobs wait for a new plan`, and
  `stego: jobs lost on run N …`: the file changed after its nonzero
  coefficients were counted. The writer was skipped and the next attempt
  replans it. Investigate repeated changes on the same file.
- `stego: run N wedged` after `STALLED` or `NO PROGRESS`: a job
  exceeded its deadlines or stopped responding. Its process tree was
  stopped. The stage retries from the saved outputs. At
  `STEGO FAILED` after three failures, inspect the preceding log.
- `PHOTO DOWNLOAD INCOMPLETE`: more than 1% of downloads failed in three
  attempts. The message counts the reasons, and
  `/workspace/photos/fetch-report.json` gives each photo's. Retry later if a
  host is down (`error`, after its retries). `gone` means the source no longer
  has the photo, `http-4xx` that it refused the request, `not-original` that
  it sent a file that is not the listed original (another size, or no EXIF
  camera tags; Flickr), `too-large` that the response exceeded the listed
  size, the requested ZIP range or 256 MiB for a row without a size,
  `damaged-jpeg` that bytes with the listed digest do not decode cleanly,
  `unsupported-frame` that the study does not decode this kind of JPEG, and
  `not-uploaded` that a pinned Flickr original is missing from
  `/workspace/photos` or differs from its SHA-256 (step 5).
  Retrying does not change these; when every failure is one of them, the
  stage makes no further pass. `ALLOW_PARTIAL=1` permits continuing under the protocol's
  partial-data rule. A message `photos: N of M could not be downloaded, going on without them: …`
  ends with the reason: at most 1% is missing, the census exists already and
  stays as it is, or `ALLOW_PARTIAL=1` accepted a larger share.
- `SETUP TIME of N minutes is spent …`, `SETUP TIME SPENT …`, or an
  install/build failure: setup consumed `SETUP_MINUTES` (120 by default).
  The process tree stopped and the step remains incomplete. The pod can
  remain allocated and billable. In the main GPU stage
  (`gpu_stage.sh`), the stage packages available records. With
  `STOP_WHEN_DONE=1` and `RUNPOD_POD_ID` set, it waits at most
  `HOLD_HOURS` for download and requests shutdown. Any failure to stop
  yields `COULD NOT STOP THE POD`. A missing ID logs
  `RUNPOD_POD_ID is not set …`; setting `STOP_WHEN_DONE=0` disables
  shutdown without a separate log message. Check the named log. Retry
  transient network failures; pip and Cargo reuse their caches. If the
  issue persists, save the log and stop or remove the pod.
- `RUST INSTALL FAILED`: Rust installation failed three times. Retry and
  inspect `/workspace/real-stego/rustup.log` if it recurs.
- `NO MAIN-STAGE LISTS in this pack`: the archive is for screening and
  lacks the finalist lists. Upload and unpack the main-stage archive.
- `THE BUILT TOOLS DO NOT RUN ON THIS POD`: inspect the end of
  `/workspace/real-stego/build-costs.log`.
- `WARNING: HALF B TOO SMALL`: fewer than 1,000 clean images or 30 device
  groups. Screening can continue. The main run stops for review of `parts: …`.
- `cpu_stage.sh is already running on this pod` or `screen_gpu.sh …`:
  follow the existing instance's log.
- `STEGO FAILED (exit N) or incomplete`: the stage is incomplete after
  three attempts. Inspect earlier lines, resolve disk or memory limits,
  and retry.
- `shard i/N: … this pod does that share now`: the first pod took over a
  missing or silent helper. If `SHARD i/N FAILED here too` follows, inspect
  the preceding lines on the first pod.
- `SHARD i/N GAVE UP`: a helper waited 12 hours for the first pod's
  tools, census, and authorization. The first pod grants it only after
  preflight passes and it starts writing. Inspect the first pod's log.
- `shard i/N was taken over by the first pod`: the helper started after
  its shard had been taken over. Remove the helper.
- `MERGING THE SHARES FAILED` and `CONFLICT`: two journals disagree
  about the same image. Preserve the log and both journals for diagnosis.
- `CUDA out of memory` in a training log: the batch is fixed and nothing
  splits it. Rerun the GPU script with a smaller `BATCH`. Every run whose
  recipe differs trains again, so all finalists keep one batch; in the
  screening the network ranking starts anew.
- `the joint log lacks planned jobs: this pod writes them`: a share
  finished without some of its photos. The first pod writes them once
  itself and checks again.
- `THE WRITTEN JOBS DO NOT MATCH THE PLAN` and `PLAN MISMATCH`: records
  outside the plan need a new work folder; preserve the log for
  diagnosis. Planned jobs still missing after the first pod wrote them
  call for a rerun of the script.
- `CODE CHANGED since this work began`: the volume contains results from
  different scripts. Use `ALLOW_CODE_CHANGE=1` only if the changed step
  has not been reached.
- `SHARD COUNT CHANGED`: resume with the previous shard count and indices.
- `CENSUS CHANGED`: restore the original `census.csv` or review the
  decision to rerun the experiment.
- `SCREEN FEATURES INCOMPLETE`: see `/workspace/real-stego/screen.log`.
  Retry; completed feature rows are reused.
- `SCREEN ASSESSMENT FAILED`: features are complete. Inspect the
  assessment error at the end of `/workspace/real-stego/screen.log`.
- `CONVOLUTIONAL RANKING FAILED or stopped`: training failed or the
  watchdog reported `NO PROGRESS` or `TIME LIMIT` in
  `/workspace/real-stego/screen_cnn.log`. Retry `screen_gpu.sh` and
  inspect that log if the failure recurs.
- `THE FIRST POD'S TOOLS DO NOT RUN ON THIS POD`: the helper's image
  differs. It wrote no results. Replace it with a pod using the first
  image, or let the first pod take over.
- `WRITER MISSING`: the writer was not built or is not accessible.
  Nothing has been written by that invocation.
- `FENCED` or `this share is no longer this pod's`: the first pod took
  over or a newer helper took the share. The old worker stopped its
  subprocesses. Only files moved by the first pod reach the shared output.
  Remove the superseded helper.
- `TAKING THE HELPER'S RESULTS FAILED`: the first pod could not move the
  helper's output. Inspect earlier lines and retry the stage; the move
  can be retried.
- `VARIANTS CHANGED under names that already have results`: an existing
  variant name now refers to a different rule, model or size. Resolve the
  identity mismatch before resuming.
- `THE BRACKET WOULD CHANGE WHAT THE RUN HAS WRITTEN`: on the laptop,
  `bracket.py` rejected lists that would redefine existing variants.
  No lists were written.
- `CONTROL EXPERIMENT … FAILED or timed out`: the control failed,
  often during a BOSSbase or BOWS2 download. Retry and inspect
  `/workspace/real-stego/control.log` if it recurs.
- `MODE 2 NULL TEST FAILED (network)`: the network distinguishes
  files with and without a hidden record. Development proposes no mode-2
  rung and confirmation cannot admit it. Mode 1 is unaffected.
- `NOT RECORDED`: the recorded hash of `dev-seal.json` is absent.
  The held-out test stays sealed.
- `THE TEST STAYS CLOSED` and `seal: … is not as sealed`: a sealed
  input used by confirmation changed. The test remains sealed.
- `NOT SEALED`: a named input was missing when the GPU stage tried to
  seal development. Rerun `gpu_stage.sh`.
- `test scores still missing`: if only the other half is missing, the
  current half exits 8 after recording its own completion. If its own
  scores are missing, exit 3 makes `run_stage.sh` retry.
- `ANOTHER POD IS DECIDING`: another process holds the publication lock.
  Exit 7 returns the attempt to the retry budget. The lock is released
  when the last writer exits. `PUBLISH_HOURS` sets the publication limit
  (12 hours by default).
- `THE CLAIM OF THIS RUN WAS TAKEN OVER`: this run lost its lease.
  The replacement run will publish the decision and archive.
- `NO WORK DONE for … minutes`: the watchdog stopped a step that
  completed no work within `IDLE_MINUTES`. After retry exhaustion,
  the stage fails and the observer alerts.
- `CHAIN … FAILED` or `development analysis not run: runs recorded as failed`:
  a model failed (`runs/NAME.failed`). The stage withholds dependent models,
  scores, development analysis, and sealing. Check the log after retry
  exhaustion.
- `the confirmation of this seal is decided already`: the decision and
  archive exist, `confirm.complete` binds the seal and archive SHA-256,
  and secondary window modes are complete. A retry reuses them. Missing
  secondary modes are recomputed. A missing, empty or mismatched archive
  is rebuilt and offered for download (`its results are packed again`).
- `CONFIRMATION DONE, BUT THE SECONDARY WINDOW MODES FAILED`: the main
  decision is recorded. Rerunning computes only the secondary window modes
  from protocol section 9.1 and repacks. Inspect
  `/workspace/real-stego/secondary-test.log` if the issue recurs.
- `NOTHING TO CONFIRM`: none of the development winners met the power
  requirement. The result goes to `admit-confirm.json`, bound to the
  development seal. Earlier results in the same directory are set aside
  as `.superseded`. The report shows confirmation only for its own seal.
- `THE CENSUS WAS MADE WITHOUT THIS PACK'S EXCLUSION LIST`: the existing
  census used a different or missing `exposed.json`. Stop and review
  whether to rebuild the census and all dependent outputs.
- `THE NETWORK RANKING IS INCOMPLETE`: the ranking exists without a
  complete `pilot.json`. Rerun `screen_gpu.sh`, then retry the CPU stage.
- `RESULTS NOT PACKED`: result packaging failed, which can include
  failures listing files. Files remain on the volume. Screening exits
  without reporting `screening done`.
- `NOTHING TO DOWNLOAD: no archive was packed`: the pod stops without
  waiting for download after a packing failure. The files remain on the
  volume. Diagnose the earlier error before repacking from another pod.
- `… training identity changed … training it again`: a previous model
  used a different photo list. Retraining is expected after an intended
  list change. Investigate unexpected changes.
- `files differ from the manifest; NOT acknowledged`: the download failed
  verification. Retry `fetch_results.sh`.
- `Too many authentication failures`: add `-o IdentitiesOnly=yes` so the
  client offers `~/.ssh/runpod`. The fetcher already sets this.
- `refused-capacity` and per-image `error` rows in `stego.jsonl` are
  reported outcomes and do not require restarting.

The laptop's thermal limits apply to local work.

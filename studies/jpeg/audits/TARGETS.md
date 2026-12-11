# JPEG study verification targets

The Rust research crate is checked on native Linux x86-64 with Rust 1.99.1. The native tests cover numerical routines and writer-adjacent examples used by the research scripts. The production writer is the separate `stego-core` revision recorded in `server/stego-core.rev`.

| Component | Target | Checks |
| --- | --- | --- |
| Rust research crate | `x86_64-unknown-linux-gnu` | Format, all-target Clippy, debug tests, release library tests |
| JPEG study with the pinned writer | Linux x86-64, CPU | Synthetic write, extraction, training, scoring and archive checks |
| Main GPU stages | Linux x86-64, CUDA | Hardware rehearsal on the exact deployment is required before launch |

Other native architectures and GPU backends have no current verification record. Checked size arithmetic protects the NPY input parser on narrower architectures. A native 32-bit runtime has not been exercised.

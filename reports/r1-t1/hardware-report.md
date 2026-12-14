# R1-T1 — Hardware & Environment Audit Report

**Project:** MyMusicVideo
**Task:** R1-T1 Hardware & Environment Audit
**Date:** 2026-12-14
**Machine:** `redacted` (local workstation)
**Method:** Read-only audit + synthetic benchmarks. No packages installed, no system changes, no sudo, no personal media scanned, no model weights downloaded.

> Legend for status: **VERIFIED** = confirmed by an executed test · **AVAILABLE** = detected, not functionally tested · **POTENTIAL** = theoretically compatible · **MISSING** = absent · **FAILED** = test failed · **SKIPPED** = skipped (reason given) · **TIMEOUT** = time limit hit · **UNKNOWN** = insufficient data.

---

## A. Executive Summary

This is a **modern AMD "Phoenix" laptop**: Ryzen 7 7840H (8C/16T, Zen 4, AVX-512) with a **Radeon 780M integrated GPU** (RDNA3, 2 GB dedicated VRAM + ~6.7 GB shared GTT). It is a capable **CPU-first workstation for 1080p audio/video analysis**, and the iGPU is usable for **VAAPI hardware H.264 encode/decode** (both verified end-to-end).

Key measured facts:
- **Software H.264 1080p30 encode:** ~2.0 s for 10 s of video → **~148 FPS, RTF ≈ 4.9×** (libx264 preset fast, CRF 23).
- **Software decode:** ~1000 FPS (**RTF ≈ 34×**); **VAAPI decode:** ~612 FPS (RTF ≈ 20×).
- **VAAPI H.264 encode:** ~140 FPS (RTF ≈ 4.6×), file validated by full decode.
- **FFT cross-correlation (NumPy):** 60 s / 48 kHz signal, 137 ms shift recovered with **0-sample error** in 0.89 s.
- **OpenCV:** Farneback optical flow **~27 FPS @ 640×360**; Var-of-Laplacian **~33 FPS @ 1080p**; frame-diff **~273 FPS @ 1080p**.
- **NumPy matmul:** ~**442 GFLOPS** (fp32, OpenBLAS) — strong for a laptop.

**Principal constraints:**
1. **Only ~13.3 GiB RAM visible** (16 GB physical; ~2 GB reserved for iGPU UMA) and **swap was 100 % full** at audit time → memory-pressure risk for large video buffers and CPU ML.
2. **No CUDA, no ROCm, no usable GPU compute for ML.** ONNX Runtime exposes **CPU only**. PyTorch is absent. The iGPU is acceleration-grade only for **video codecs (VAAPI)**, not for general compute.
3. **Missing core DSP/CV libraries:** SciPy, librosa, soundfile, torch, mediapipe, essentia, PySceneDetect, OR-Tools, pytest, matplotlib are all absent.
4. **FFmpeg is 4.4.2** (old): no AMF encoder, no AV1 VAAPI encoder, no `libsvtav1`/`librav1e`; VAAPI H.264/HEVC/VP9 only.
5. **CPU governor is `powersave`** — sustained throughput may be lower/more variable than on a performance governor (not changed per constraints).
6. **Local generative video (Wan 2.2 / LTX-Video) is effectively infeasible** on this hardware in practical terms (no torch, no ROCm, 2 GB VRAM, 13 GB RAM). This is a hardware-derived judgment, not a model run.

**Bottom line:** Excellent **CPU-only** platform for R1 research on audio sync/MIR and CV at proxy/1080p scale; solid **video-codec acceleration** via VAAPI; **weak for local deep learning** and **unsuitable for local diffusion video generation**.

---

## B. Hardware

| Component | Detail |
|---|---|
| CPU | AMD Ryzen 7 7840H w/ Radeon 780M Graphics (Zen 4 "Phoenix"), family 25, model 116 |
| Cores / Threads | 8 physical / 16 logical (2 threads/core, 1 socket) |
| Clocks | 400 MHz – 5137 MHz; governor `powersave` |
| SIMD | SSE … SSE4.2, AVX, AVX2, **FMA**, **AVX-512** (F, DQ, CD, BW, VL, BF16, VNNI, VBMI, VBMI2), VAES, SHA-NI, AES |
| Caches | L1d/L1i 256 KiB×8 each, L2 8 MiB, L3 16 MiB |
| RAM total | **13.34 GiB** visible (MemTotal 13,983,932 kB) |
| RAM available @ audit | ~5.4 GiB (heavy desktop session running) |
| Swap | 2 GiB `/swapfile` — **100 % used at audit time** |
| cgroup | v2, **no memory.max / cpu.max limit** observed (nproc = 16) |
| GPU | **AMD Radeon 780M** (RADV GFX1103_R1, RDNA3), PCI `1002:15bf`, driver `amdgpu` |
| GPU memory | **2.0 GiB dedicated** (UMA carveout) + **6.67 GiB shared GTT** |
| OpenGL | Mesa 23.2.1, "Accelerated: yes", core profile 4.6 |
| Vulkan | Instance 1.3.204, device 1.3.255, driver `radv`/Mesa 23.2.1, conformance 1.3.0.0 |
| DRM render node | present — **user read+write** |
| Storage | **NVMe SSD** (931.5 GB), root filesystem |
| Filesystem | **ext4**, 464 GB total, **117 GB free** (74 % used) |
| Display outputs | DP-1…DP-6 present on card1 |

**RAM note:** "13 GiB" ≈ 16 GB − iGPU reservation/overhead. With swap already saturated, large in-RAM frame buffers (e.g., full 1080p sequences) must be streamed, not held in memory.

---

## C. Software Environment

**OS:** Ubuntu 22.04.3 LTS (jammy), kernel **6.8.0-149-generic**, x86_64.

### Toolchain

| Tool | Present | Version |
|---|---|---|
| Python | ✅ | 3.10.12 (`/usr/bin/python3`) |
| pip | ✅ | 22.0.2 |
| uv | ✅ | 0.11.28 |
| venv | ✅ | stdlib OK (no active venv) |
| Conda | ❌ | — |
| Git | ✅ | 2.34.1 |
| GCC | ✅ | 11.4.0 |
| Clang | ❌ | — |
| CMake | ✅ | 4.5.1 |
| Ninja | ❌ | — |
| FFmpeg | ✅ | 4.4.2-0ubuntu0.22.04.1 |
| FFprobe | ✅ | 4.4.2 |

### Python libraries (system interpreter, import-tested)

| Library | Installed | Version | Import | Notes / error |
|---|---|---|---|---|
| numpy | ✅ | 2.2.6 | OK | OpenBLAS 0.3.29 (scipy-openblas, DYNAMIC_ARCH) |
| scipy | ❌ | — | — | ModuleNotFoundError |
| librosa | ❌ | — | — | ModuleNotFoundError |
| soundfile | ❌ | — | — | ModuleNotFoundError |
| cv2 (opencv) | ✅ | **5.0.0** | OK | FFMPEG YES, IPP 2026.0.0, OpenCL YES, SIMD YES, pthreads |
| av (PyAV) | ✅ | 17.1.0 | OK | — |
| matplotlib | ❌ | — | — | ModuleNotFoundError |
| pandas | ✅ | 2.3.3 | OK | — |
| jupyter | ❌ | — | — | ModuleNotFoundError |
| pytest | ❌ | — | — | ModuleNotFoundError |
| psutil | ✅ | 7.2.2 | OK | — |
| synctoolbox | ❌ | — | — | ModuleNotFoundError |
| mediapipe | ❌ | — | — | ModuleNotFoundError |
| essentia | ❌ | — | — | ModuleNotFoundError |
| scenedetect | ❌ | — | — | ModuleNotFoundError |
| opentimelineio | ❌ | — | — | ModuleNotFoundError |
| torch | ❌ | — | — | ModuleNotFoundError |
| torchaudio | ❌ | — | — | ModuleNotFoundError |
| torchvision | ❌ | — | — | ModuleNotFoundError |
| onnxruntime | ✅ | 1.23.2 | OK | Providers: AzureExecutionProvider, **CPUExecutionProvider**; device CPU |
| ortools | ❌ | — | — | ModuleNotFoundError |
| demucs | ❌ | — | — | ModuleNotFoundError |

**Summary:** 6 of 22 required libs installed (numpy, cv2, av, pandas, psutil, onnxruntime). No scipy/torch stack, no MIR stack, no CV-landmark stack.

---

## D. Hardware Acceleration

Detection separated into: hardware present → driver → runtime library → functional test.

| Technology | Hardware | Driver | Runtime | Test result | Status |
|---|---|---|---|---|---|
| VAAPI H.264 decode | Radeon 780M | `amdgpu` + `mesa-va-drivers 23.2.1` (`radeonsi_drv_video.so`) | FFmpeg 4.4 VAAPI | 300 frames in 0.49 s (~612 FPS); exit 0 | **VERIFIED** |
| VAAPI H.264 encode | Radeon 780M | same | FFmpeg `h264_vaapi` | ~2.15 s; file ffprobe-valid; full decode OK | **VERIFIED** |
| VAAPI HEVC encode | Radeon 780M | same | `hevc_vaapi` listed | not run | **AVAILABLE/POTENTIAL** |
| VAAPI VP9 encode | Radeon 780M | same | `vp9_vaapi` listed | not run | **AVAILABLE/POTENTIAL** |
| AV1 encode (HW) | RDNA3 has AV1 encoder | same | **no AV1 VAAPI encoder in ffmpeg 4.4** | n/a | **POTENTIAL** (needs newer FFmpeg) |
| Vulkan (compute/display) | Radeon 780M | Mesa RADV 23.2.1 | `vulkaninfo` shows device | enumeration only; no compute test | **AVAILABLE** |
| OpenCL | Radeon 780M (assumed) | — | `clinfo` **absent**; OpenCV built **with** OpenCL | not tested | **POTENTIAL/UNKNOWN** |
| ROCm | Radeon 780M | — | `rocminfo`/`rocm-smi` **absent** | not installed | **MISSING** |
| CUDA / NVENC / NVDEC | none | — | ffmpeg lists `*_nvenc`/`*_cuvid` | no NVIDIA HW | **MISSING** (N/A hardware) |
| Intel Quick Sync | none | intel VA drivers present but no Intel GPU | `h264_qsv` listed | not applicable | **MISSING** (N/A hardware) |
| AMD AMF | Radeon 780M | amdgpu | **no `*_amf` encoder in ffmpeg 4.4** | not tested | **MISSING** (build) |
| VDPAU | present in ffmpeg | `mesa-vdpau-drivers 23.2.1` | `vdpau` hwaccel | not run | **AVAILABLE** |

> Note: "listed in `ffmpeg -encoders`" is **not** proof of function. Only VAAPI H.264 encode + decode were actually executed and validated.

---

## E. Benchmark Results

All synthetic; temp dir under a private temporary directory; total temp footprint well under 512 MB; per-command limit 60 s respected.

| Benchmark | Backend | Parameters | Time | FPS / RTF | Peak RAM | Status |
|---|---|---|---|---|---|---|
| BENCH-001 (×3) | libx264 | 1080p30, 10 s, testsrc2, preset fast, CRF 23, yuv420p | 2.17 / 2.03 / 1.83 s (median **2.03 s**) | **~148 FPS / RTF 4.93×** | ~797–846 MiB | **PASS** |
| BENCH-002 sw decode (×3) | FFmpeg SW | 300 frames → null | 0.35 / 0.29 / 0.29 s (median **0.29 s**) | **~1034 FPS / RTF 34.5×** | ~166 MiB | **PASS** |
| BENCH-002 hw decode | VAAPI | 300 frames → null | **0.49 s** | ~612 FPS / RTF 20.4× | ~161 MiB | **PASS** |
| BENCH-003 hw encode (×3) | h264_vaapi | 1080p30, 10 s, qp 23 | 2.23 / 2.15 / 2.14 s (median **2.15 s**) | **~139 FPS / RTF 4.65×** | ~120 MiB | **PASS** (decode-validated) |
| BENCH-004 FFT xcorr | NumPy | 60 s @ 48 kHz mono, seed 42, true shift 137 ms | **0.89 s** | error **0 samples** | ~481 MiB | **PASS** |
| BENCH-005 decode | OpenCV | 300 frames, 1080p, gray | 0.965 s | 310.9 FPS | ~228 MiB | **PASS** (baseline) |
| BENCH-005 Var-of-Laplacian | OpenCV | 300 frames, 1080p | 8.95 s | **33.5 FPS** (~27 ms/frame) | ~228 MiB | **PASS** |
| BENCH-005 Frame diff | OpenCV | 300 frames, 1080p | 1.10 s | **273 FPS** | ~228 MiB | **PASS** |
| BENCH-005 Farneback flow | OpenCV | 300 frames, **640×360** | 11.01 s | **27.3 FPS** (~37 ms/pair) | ~228 MiB | **PASS** |
| BENCH-006 CPU matmul | NumPy/OpenBLAS | fp32 2048×2048, median of 5 | **0.0379 s** | **~442 GFLOPS** | ~120 MiB | **PASS** |
| BENCH-006 GPU matmul | ONNX RT | — | — | — | — | **SKIPPED** (no GPU provider) |

### BENCH-004 detail
- Expected shift: **6576 samples = 137.0 ms** (zero-padded delay, not circular).
- Measured delay: **6576 samples = 137.0 ms**; **absolute error = 0 samples** (PASS: ≤ 1 sample).
- Time **0.89 s**, peak RAM **~492 MB**. NumPy-only path (SciPy absent).

### Benchmark interpretation
- **Software x264 is already very fast on this CPU** (~148 FPS 1080p) thanks to AVX-512/OpenBLAS-class SIMD. On this synthetic workload **VAAPI encode was not faster** than x264 (2.15 vs 2.03 s) and produced a **larger** file (13.77 MB vs 8.00 MB) because `-qp 23` (VAAPI) is **not comparable** to `-crf 23` (x264). **No quality conclusion** is drawn from size/speed.
- **VAAPI decode was slower than software decode** on this short, already-cached clip (0.49 vs 0.29 s) — expected startup/transfer overhead dominates small jobs. At longer durations / higher resolutions HW decode usually wins; this was **not** measured here.
- These are **smoke benchmarks**, not tuned pipelines.

---

## F. Technology Feasibility

| Technology | Local feasibility | Evidence | Limitations | Status |
|---|---|---|---|---|
| FFT cross-correlation (NumPy) | **High** | BENCH-004: 0-error, 0.89 s | SciPy absent (numpy fallback fine) | **VERIFIED** |
| GCC-PHAT | High | numpy present | must implement + validate | **POTENTIAL** |
| Chroma / MIR (librosa) | Medium | CPU fast; libs absent | install librosa/soundfile | **MISSING** |
| Dynamic Time Warping | Medium | numpy present | no scipy/librosa; pure-numpy DTW slow at scale | **MISSING** |
| Sync Toolbox | Medium | numpy fast | needs torch + librosa | **MISSING** |
| Beat tracking | Medium | CPU capable | librosa absent | **MISSING** |
| Source separation (Demucs) | **Low** | no torch; CPU-only; 13 GB RAM | slow on CPU, RAM-constrained | **MISSING** |
| Optical Flow (Farneback) | Medium | **27 FPS @ 640×360**, 1080p much slower | full-res flow expensive | **VERIFIED** |
| Face Landmarks (MediaPipe) | Medium | CPU-capable libs exist | mediapipe absent | **MISSING** |
| Pose Estimation | Medium | CPU feasible with light models | mediapipe/torch absent | **MISSING** |
| Hand Tracking | Medium | as above | mediapipe absent | **MISSING** |
| Shot Detection (PySceneDetect) | High | OpenCV present; scenedetect absent | install scenedetect | **MISSING** |
| Visual Feature Extraction | High | cv2 5.0.0 w/ FFMPEG+IPP | depth of feature tests pending | **AVAILABLE** |
| Proxy generation | High | BENCH-001/003 valid files; scale/fps filters | none major | **VERIFIED** |
| HW decode | High | VAAPI 612 FPS | short-clip overhead | **VERIFIED** |
| HW encode | High | VAAPI 139 FPS, validated | qp≠crf; larger files | **VERIFIED** |
| 1080p rendering | High | ~148 FPS encode, ~1034 FPS decode, 442 GFLOPS | RAM pressure | **AVAILABLE** |
| 4K rendering | Medium | AVX-512; 4× pixel volume | ~4× slower; 13 GB RAM risk | **POTENTIAL** |
| VFR processing | Medium | ffmpeg fps/setpts present | not benchmarked | **POTENTIAL** |
| GPU ML (ROCm/ONNX GPU) | **Very low** | no ROCm, ORT CPU-only | iGPU + no stack | **MISSING** |
| Local image-to-video (Wan 2.2 / LTX-Video) | **Very low** | no torch, no ROCm, 2 GB VRAM, 13 GB RAM | diffusion needs far more; requires official-doc verification | **POTENTIAL/UNKNOWN** |

### Generative video — explicit caveat
Wan 2.2 and LTX-Video are **not** installed and were **not** run. No weights downloaded. Based strictly on **our measured environment** (no PyTorch, no ROCm, 2 GB dedicated VRAM, 13.3 GiB RAM, CPU-only ONNX Runtime), practical local image-to-video diffusion is **infeasible on this machine** without major changes. Exact model VRAM/compute requirements must be taken from the **official model cards** — this was **not** verified here and is flagged for a separate research task.

---

## G. Recommended Technology Stack

### 1. Minimal CPU-only stack (recommended starting point for R1-T2)
- **Base:** Python 3.10 + `uv` venv (no sudo), NumPy 2.2.6, OpenCV 5.0.0, PyAV 17.1.0, pandas 2.3.3, psutil.
- **Audio/DSP:** NumPy FFT (verified) → add **SciPy** for signal primitives and **soundfile** for I/O.
- **Video:** FFmpeg CLI (libx264/libx265) for proxies; OpenCV for frame analysis.
- **Pros:** works today, no installs beyond pip, fully verified compute paths, low RAM.
- **Cons:** no MIR/landmarks libraries yet; no GPU ML.
- **Needed:** `scipy soundfile` (+ `librosa` next).

### 2. Hardware-accelerated stack (video pipeline)
- **Base:** stack #1 + **VAAPI** decode/encode via FFmpeg on a DRM render node.
- **Pros:** offloads codec work from CPU; verified H.264 encode/decode; enables parallel CPU analysis while GPU transcodes.
- **Cons:** FFmpeg 4.4 limits (no AMF, no AV1 VAAPI); quality knobs differ from x264; HW decode overhead on short clips.
- **Needed:** optionally newer FFmpeg build for AV1/HEVC tuning; `vainfo`/`clinfo` for diagnostics (not installed).

### 3. Extended stack with local ML models
- **Base:** stack #2 + **ONNX Runtime CPU** (present) for lightweight models; add **PyTorch (CPU)** and **MediaPipe** only if needed.
- **Pros:** ONNX CPU inference verified (442 GFLOPS BLAS); enough for small landmark/embedding models at reduced frame rates.
- **Cons:** no GPU acceleration for ML (no CUDA/ROCm/DirectML EP); 13 GB RAM + saturated swap; Demucs/heavy models slow.
- **Needed:** `torch (CPU wheel)`, `mediapipe`, `onnxruntime` GPU EP would require Windows/DirectML or ROCm (not viable here).
- **Explicitly not recommended:** local diffusion video generation on this hardware.

---

## H. Missing Dependencies

Not installed — commands are **proposals only** (do **not** run without user approval). Prefer `uv`/venv over system pip.

**P0 — needed for first experiments (sync, I/O, proxies):**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install scipy soundfile
```
(scipy for signal primitives; soundfile for WAV/FLAC I/O. NumPy/OpenCV/PyAV/pandas already present.)

**P1 — Computer Vision & music analysis:**
```bash
pip install librosa matplotlib pytest scenedetect
# optional, heavier:
pip install mediapipe
```
(librosa pulls numba/audioread; matplotlib+pytest for research workflow; scenedetect for shot detection.)

**P2 — Additional ML & generative (defer):**
```bash
# CPU-only research tooling
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install synctoolbox essentia ortools
pip install demucs
```
(Demucs/Sync Toolbox are CPU-bound here; generative video **not** recommended on this hardware.)

Tooling gaps (system, **no install performed**): `clang`, `ninja`, `vainfo`, `clinfo`, `conda`. `conda` not required if using `uv`/venv.

---

## I. Risks and Limitations

- **Memory pressure:** swap 100 % used and only ~5.4 GiB available during audit. Concurrent video + ML may OOM/thrash. Mitigate via streaming, chunking, proxies.
- **No GPU compute for ML:** iGPU is codec-only in practice. Any "GPU" ML assumption is **unverified/false** here.
- **CPU governor `powersave`:** results may under-represent peak; not changed per constraints. Benchmark variance (BENCH-001 1.83–2.17 s) partly reflects this + desktop load.
- **FFmpeg 4.4.2 is old:** no AMF, no AV1 VAAPI, no SVT-AV1. Some modern codec paths unavailable without a newer build.
- **Short-clip bias:** HW decode appeared slower than SW; this is overhead-dominated and not representative of long-form workloads.
- **Noise from a live desktop session:** "MemAvailable" and timings fluctuate; benchmarks are indicative, not lab-grade.
- **Benchmarks are synthetic smoke tests**, not tuned pipelines; no quality/artistic assessment.
- **Generative model feasibility is inferred from hardware, not tested.** Official requirements not verified.
- **2 GB dedicated VRAM** (rest is shared system memory) — any future GPU work is tightly bounded.

---

## J. Recommendations for R1-T2

1. **Formalize a reproducible Python venv** (uv/venv, no sudo) and pin versions; add `scipy`+`soundfile` as the first approved P0 install.
2. **Build the audio-sync experiment core** next: FFT + GCC-PHAT + (later) chroma/DTW, validated on synthetic + controlled real pairs. The NumPy FFT path is already proven (0-sample error).
3. **Establish a proxy-media convention** (e.g., 720p/1080p H.264 via x264 or VAAPI) and a streaming frame-access layer to avoid RAM blowups.
4. **Benchmark at realistic durations** (1–5 min clips) to separate HW-decode startup overhead from steady-state, and test HEVC VAAPI.
5. **Decide MIR library strategy** (librosa+librosa-on-FFmpeg vs essentia) before building feature extraction; test `scenedetect` for shot boundaries.
6. **Treat ML as ONNX-CPU-first** for R1; explicitly defer PyTorch/GPU and any diffusion experiments, or scope them to a separate (better-GPU) environment.
7. **Add missing diagnostics** (`vainfo`, `clinfo`) only via approved installs when GPU-path validation is needed.
8. **Record a "baseline performance envelope"** (these numbers) to detect regressions in later rounds.

---

## Artifacts

All under `reports/r1-t1/`:
- `hardware-report.md` — this report
- `environment.json` — structured environment data
- `benchmark-results.csv` — measurements (incl. per-run + medians)
- `capabilities.json` — capability matrix
- `commands.log` — commands + exit codes (sanitized)
- `reproduce.sh` — safe reproduction script (no installs, synthetic data only, ≤60 s/cmd, temp cleaned up)

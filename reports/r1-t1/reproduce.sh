#!/usr/bin/env bash
# =============================================================================
# R1-T1 reproduce.sh — Hardware & Environment Audit (read-only, safe)
# -----------------------------------------------------------------------------
# Constraints honored:
#   * No package installation. No sudo. No driver/system-setting changes.
#   * Synthetic data only (ffmpeg lavfi testsrc2 / numpy RNG). No personal media.
#   * No model weights downloaded. No paid APIs. No network calls.
#   * Temp workspace <= 512 MB, per-command timeout 60 s, total budget ~10 min.
#   * No serial numbers / MAC addresses / tokens written to output.
#
# Usage:
#   bash reproduce.sh            # runs everything, writes results next to script
#   bash reproduce.sh env        # environment sections only
#   bash reproduce.sh bench      # benchmarks only
# =============================================================================
set -u
MODE="${1:-all}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/r1t1.XXXXXX")"
DRM_NODE="$(ls /dev/dri/renderD* 2>/dev/null | head -1)"
CSV="$HERE/benchmark-results.csv"
mkdir -p "$WORK"
trap 'rm -rf "$WORK"' EXIT
trap 'echo "Interrupted"; exit 130' INT TERM

log() { printf '%s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
section() { printf '\n===== %s =====\n' "$*"; }

# Preserve any pre-existing CSV header; otherwise create it.
if [ ! -s "$CSV" ]; then
  printf '%s\n' \
  'benchmark,run,backend,parameters,time_s,fps,rtf,size_bytes,peak_ram_mib,status,notes' > "$CSV"
fi
row() { printf '%s\n' "$*" >> "$CSV"; }

do_env() {
  section "OS / KERNEL"
  uname -a; cat /etc/os-release 2>/dev/null | grep -E 'PRETTY_NAME|VERSION_ID'

  section "CPU"
  lscpu 2>/dev/null | grep -E 'Model name|Architecture|^CPU\(s\)|Thread|Core|Socket|max MHz|min MHz'
  section "CPU SIMD (flags)"
  lscpu 2>/dev/null | grep -i '^Flags' | tr ' ' '\n' | grep -iE '^(avx|avx2|avx512f|avx512dq|avx512bw|avx512vl|avx512_bf16|avx512_vnni|fma|sse4_2)$' | sort -u

  section "RAM / SWAP"
  free -h; swapon --show 2>/dev/null

  section "STORAGE"
  df -hT .; lsblk -d -o NAME,ROTA,SIZE,TYPE,MODEL 2>/dev/null; stat -f -c 'fs=%T' .

  section "GPU / DRIVERS"
  have lspci && lspci -nnk 2>/dev/null | grep -iA3 -E 'vga|3d|display'
  ls -la /dev/dri/ 2>/dev/null || log "no /dev/dri"
  if have glxinfo; then glxinfo -B 2>/dev/null | head -10; fi
  if have vulkaninfo; then timeout 20 vulkaninfo --summary 2>/dev/null | grep -E 'deviceName|driverName|apiVersion|deviceType' ; fi
  have nvidia-smi && nvidia-smi -L 2>/dev/null || log "nvidia-smi: not found"
  have rocminfo || log "rocminfo: not found"
  have vainfo   || log "vainfo: not found"
  have clinfo   || log "clinfo: not found"

  section "TOOLCHAIN"
  for t in python3 pip3 uv conda git gcc clang cmake ninja ffmpeg ffprobe; do
    if have "$t"; then printf '%-8s %s\n' "$t" "$("$t" --version 2>&1 | head -1)"; else printf '%-8s NOT FOUND\n' "$t"; fi
  done

  section "PYTHON LIBRARIES"
  python3 - <<'PY'
import importlib, json
libs=["numpy","scipy","librosa","soundfile","cv2","av","matplotlib","pandas","jupyter",
      "pytest","psutil","synctoolbox","mediapipe","essentia","scenedetect","opentimelineio",
      "torch","torchaudio","torchvision","onnxruntime","ortools","demucs"]
res={}
for n in libs:
    try:
        m=importlib.import_module(n); res[n]={"ok":True,"ver":getattr(m,"__version__",None)}
    except Exception as e:
        res[n]={"ok":False,"err":type(e).__name__}
print(json.dumps(res,indent=0))
PY

  section "FFMPEG CAPABILITIES"
  if have ffmpeg; then
    ffmpeg -hide_banner -hwaccels 2>/dev/null
    ffmpeg -hide_banner -encoders 2>/dev/null | grep -iE 'libx264|libx265|libaom|libvpx|prores|dnxhd|vaapi|nvenc|qsv|amf' || true
    ffmpeg -hide_banner -muxers  2>/dev/null | grep -iE ' mp4| mov| matroska| wav| webm' || true
  else
    log "ffmpeg: not found"
  fi
}

do_bench() {
  cd "$WORK" || exit 1

  if have ffmpeg; then
    section "BENCH-001 software H.264 encode (x3)"
    for i in 1 2 3; do
      /usr/bin/time -f "time=%e peak_kb=%M" -o "b1_$i.t" \
        timeout 60 ffmpeg -hide_banner -loglevel error -y \
          -f lavfi -i "testsrc2=size=1920x1080:rate=30:duration=10" \
          -pix_fmt yuv420p -c:v libx264 -preset fast -crf 23 b1.mp4 2> "b1_$i.err"
      rc=$?; read -r _ tw _ pk < <(tr ' ' '\n' < "b1_$i.t" | paste -sd' ') 2>/dev/null || true
      tw=$(sed -n 's/.*time=\([0-9.]*\).*/\1/p' "b1_$i.t"); pk=$(sed -n 's/.*peak_kb=\([0-9]*\).*/\1/p' "b1_$i.t")
      fps=$(awk -v t="$tw" 'BEGIN{printf "%.2f",300/t}'); rtf=$(awk -v t="$tw" 'BEGIN{printf "%.2f",10/t}')
      pm=$(awk -v k="$pk" 'BEGIN{printf "%.1f",k/1024}')
      sz=$(stat -c '%s' b1.mp4 2>/dev/null || echo 0)
      row "BENCH-001,$i,libx264,1920x1080 testsrc2 30fps 10s preset=fast crf=23,$tw,$fps,$rtf,$sz,$pm,PASS,rc=$rc"
    done

    section "BENCH-002 software decode (x3)"
    for i in 1 2 3; do
      /usr/bin/time -f "time=%e peak_kb=%M" -o "b2_$i.t" \
        timeout 60 ffmpeg -hide_banner -loglevel error -y -i b1.mp4 -f null - 2>/dev/null
      tw=$(sed -n 's/.*time=\([0-9.]*\).*/\1/p' "b2_$i.t"); pk=$(sed -n 's/.*peak_kb=\([0-9]*\).*/\1/p' "b2_$i.t")
      fps=$(awk -v t="$tw" 'BEGIN{printf "%.2f",300/t}'); rtf=$(awk -v t="$tw" 'BEGIN{printf "%.2f",10/t}')
      pm=$(awk -v k="$pk" 'BEGIN{printf "%.1f",k/1024}')
      row "BENCH-002,$i,software,decode b1.mp4 300 frames to null,$tw,$fps,$rtf,,$pm,PASS,"
    done

    if [ -n "${DRM_NODE:-}" ]; then
      section "BENCH-002 hardware decode (vaapi)"
      /usr/bin/time -f "time=%e peak_kb=%M" -o b2h.t \
        timeout 60 ffmpeg -hide_banner -loglevel error -y -hwaccel vaapi -hwaccel_device "$DRM_NODE" \
          -hwaccel_output_format vaapi -i b1.mp4 -f null - 2> b2h.err
      rc=$?
      if [ "$rc" -eq 0 ]; then
        tw=$(sed -n 's/.*time=\([0-9.]*\).*/\1/p' b2h.t); pk=$(sed -n 's/.*peak_kb=\([0-9]*\).*/\1/p' b2h.t)
        fps=$(awk -v t="$tw" 'BEGIN{printf "%.2f",300/t}'); rtf=$(awk -v t="$tw" 'BEGIN{printf "%.2f",10/t}')
        pm=$(awk -v k="$pk" 'BEGIN{printf "%.1f",k/1024}')
        row "BENCH-002,hw,vaapi,decode b1.mp4 hwaccel=vaapi,$tw,$fps,$rtf,,$pm,PASS,"
      else
        row "BENCH-002,hw,vaapi,decode b1.mp4 hwaccel=vaapi,,,,,,FAILED,see b2h.err"
      fi

      section "BENCH-003 hardware H.264 encode (x3)"
      for i in 1 2 3; do
        /usr/bin/time -f "time=%e peak_kb=%M" -o "b3_$i.t" \
          timeout 60 ffmpeg -hide_banner -loglevel error -y -vaapi_device "$DRM_NODE" \
            -f lavfi -i "testsrc2=size=1920x1080:rate=30:duration=10" \
            -vf 'format=nv12,hwupload' -c:v h264_vaapi -qp 23 b3.mp4 2> "b3_$i.err"
        rc=$?
        tw=$(sed -n 's/.*time=\([0-9.]*\).*/\1/p' "b3_$i.t"); pk=$(sed -n 's/.*peak_kb=\([0-9]*\).*/\1/p' "b3_$i.t")
        fps=$(awk -v t="$tw" 'BEGIN{printf "%.2f",300/t}'); rtf=$(awk -v t="$tw" 'BEGIN{printf "%.2f",10/t}')
        pm=$(awk -v k="$pk" 'BEGIN{printf "%.1f",k/1024}'); sz=$(stat -c '%s' b3.mp4 2>/dev/null || echo 0)
        if [ "$rc" -eq 0 ] && timeout 60 ffmpeg -hide_banner -loglevel error -i b3.mp4 -f null - 2>/dev/null; then
          row "BENCH-003,$i,h264_vaapi,1920x1080 testsrc2 qp=23,$tw,$fps,$rtf,$sz,$pm,PASS,decode-validated"
        else
          row "BENCH-003,$i,h264_vaapi,1920x1080 testsrc2 qp=23,$tw,$fps,$rtf,$sz,$pm,FAILED,rc=$rc"
        fi
      done
    else
      row "BENCH-003,1,h264_vaapi,n/a,,,,,,SKIPPED,no DRM render node found"
    fi
    section "temporary files:"; ls -lh b1.mp4 b3.mp4 2>/dev/null; du -sh "$WORK"
  else
    row "BENCH-001,1,libx264,n/a,,,,,,SKIPPED,ffmpeg not found"
  fi

  section "BENCH-004 FFT cross-correlation (NumPy)"
  timeout 60 python3 - <<'PY'
import numpy as np, time, resource, json
sr=48000; dur=60; D=int(round(sr*137/1000))
rng=np.random.default_rng(42); x=rng.standard_normal(sr*dur)
y=np.concatenate([np.zeros(D), x[:-D]])
t0=time.perf_counter()
n=len(x); nfft=1<<(2*n-1).bit_length()
corr=np.fft.irfft(np.fft.rfft(x,nfft)*np.conj(np.fft.rfft(y,nfft)),nfft)
lags=np.arange(nfft); lags=np.where(lags>nfft//2,lags-nfft,lags)
lag=int(lags[int(np.argmax(corr))]); meas=-lag; err=abs(meas-D)
dt=time.perf_counter()-t0; pk=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(expected=D,measured=meas,err_samples=err,time_s=round(dt,4),peak_ram_kb=pk,pass_=bool(err<=1))))
# emit CSV line to stdout marker is handled by caller if desired
PY

  section "BENCH-005 OpenCV"
  if python3 -c 'import cv2' 2>/dev/null && [ -f b1.mp4 ]; then
    timeout 60 python3 - b1.mp4 <<'PY'
import cv2,time,json,sys,numpy as np
p=sys.argv[1]
def run(mode,tw,th):
    cap=cv2.VideoCapture(p); n=0; prev=None; t0=time.perf_counter()
    while True:
        ok,f=cap.read()
        if not ok: break
        if (f.shape[1],f.shape[0])!=(tw,th): f=cv2.resize(f,(tw,th),interpolation=cv2.INTER_AREA)
        g=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY)
        if mode=="vol": cv2.Laplacian(g,cv2.CV_64F).var()
        elif mode=="diff" and prev is not None: np.mean(cv2.absdiff(g,prev))
        elif mode=="flow" and prev is not None: cv2.calcOpticalFlowFarneback(prev,g,None,0.5,3,15,3,5,1.2,0)
        if mode in ("diff","flow"): prev=g
        n+=1
    dt=time.perf_counter()-t0; cap.release()
    print(f"{mode}: frames={n} {tw}x{th} time={dt:.3f}s fps={n/dt:.2f}")
run("decode",1920,1080); run("vol",1920,1080); run("diff",1920,1080); run("flow",640,360)
PY
  else
    log "BENCH-005 SKIPPED (cv2 or b1.mp4 missing)"
  fi

  section "BENCH-006 ML runtime"
  timeout 60 python3 - <<'PY'
import numpy as np,time,json,resource
try:
    import onnxruntime as ort; prov=ort.get_available_providers()
except Exception as e:
    prov=[f"onnxruntime unavailable: {e}"]
rng=np.random.default_rng(0); N=2048
A=rng.standard_normal((N,N)).astype(np.float32); B=rng.standard_normal((N,N)).astype(np.float32)
for _ in range(2): A@B
t=[]; 
for _ in range(5):
    s=time.perf_counter(); A@B; t.append(time.perf_counter()-s)
med=float(np.median(t))
print(json.dumps(dict(providers=prov,matmul_median_s=round(med,4),gflops=round(2*N**3/med/1e9,2),
     peak_ram_kb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))
PY
}

case "$MODE" in
  env)   do_env ;;
  bench) do_bench ;;
  all)   do_env; do_bench ;;
  *) echo "usage: $0 [all|env|bench]"; exit 2 ;;
esac

section "DONE"
log "CSV appended to: $CSV"
log "Temp workspace removed: $WORK"

# Modal GPU renderer for the DIM passes (dim_shot.py). Job: "SHOT:FRAMES[:WxH]", FRAMES as dim_shot takes them
# ("0", "0-119/2", "list:0,40,80"). Returns a tar of the shot folder (static passes + per-frame passes).
import io, os, subprocess, tarfile, time
import modal
app = modal.App("dim-render")
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("wget", "xz-utils", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libgl1", "libegl1")
         .run_commands("mkdir -p /opt/b53 && cd /opt/b53 && wget -q https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz"
                       " && tar xf blender-5.3.0-linux-x64.tar.xz && rm blender-5.3.0-linux-x64.tar.xz")
         .add_local_file("dim_cast.tgz", "/root/dim_cast.tgz", copy=True)
         .run_commands("cd / && tar xzf /root/dim_cast.tgz && rm /root/dim_cast.tgz")
         .add_local_dir("dim", "/home/user/dim/s"))              # scripts: small, change without a new bundle
GPU = os.environ.get("RENDER_GPU") or "L4"
A = "/home/user/dim"
@app.function(image=image, gpu=GPU, cpu=4, memory=24576, timeout=3 * 3600, max_containers=int(os.environ.get("RENDER_MAX", "12")), retries=1)
def render(job: str):
    p = job.split(":"); shot = p[0]; res = p[-1] if "x" in p[-1] else "1080x1920"; fr = ":".join(p[1:-1] if "x" in p[-1] else p[1:])
    tag = job.replace(":", "_").replace(",", "-").replace("/", "s"); out = f"/tmp/{shot}"; t = time.time()
    cmd = f"/opt/b53/blender-5.3.0-linux-x64/blender -b -noaudio -P {A}/s/dim_shot.py -- {shot} {out} {A}/cast {fr} {res} gpu"
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    log = f"JOB {job} rc {r.returncode} s {round(time.time() - t)}\n" + "\n".join(l for l in lines if l.startswith(("DEVICE", "CAST", "FRAME", "STATIC", "ALL DONE"))) + "\n"
    if r.returncode or not any(l.startswith("ALL DONE") for l in lines):
        log += "\n".join([l for l in lines if "Error" in l or "Traceback" in l][-20:]) + "\n" + "\n".join(lines[-25:])
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        if os.path.isdir(out): tf.add(out, arcname=shot)
    return tag, buf.getvalue(), log
@app.local_entrypoint()
def main(jobs: str = ""):
    jobs = jobs.split() or open("dim_jobs.txt").read().split()
    os.makedirs("out", exist_ok=True); print("JOBS", len(jobs), flush=True)
    tag = os.environ.get("RELEASE_TAG", "")
    for res in render.map(jobs, return_exceptions=True, order_outputs=False):
        if isinstance(res, BaseException): print("JOB_FAILED", repr(res)[:300], flush=True); continue
        name, data, log = res
        print(log, flush=True)
        name = f"{name}.tar"; open(f"out/{name}", "wb").write(data)
        open("index.txt", "a").write(name + "\n")
        if tag:
            for k in range(3):
                u = subprocess.run(["gh", "release", "upload", tag, f"out/{name}", "--clobber"], capture_output=True, text=True)
                if u.returncode == 0: os.remove(f"out/{name}"); break
                print("UPLOAD_RETRY", name, u.stderr[-200:], flush=True); time.sleep(5)

# Render missing Kaaba-long frames on Modal GPUs. Each job "SHOT:a:b" renders frames a..b and returns a tar of the PNG/JSON files.
import io, os, glob, subprocess, tarfile, time
import modal

app = modal.App("kaaba-render")
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("wget", "xz-utils", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libgl1", "libegl1")
         .run_commands("mkdir -p /opt/b53 && cd /opt/b53 && wget -q https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz"
                       " && tar xf blender-5.3.0-linux-x64.tar.xz && rm blender-5.3.0-linux-x64.tar.xz")
         .add_local_file("bundle.tgz", "/root/bundle.tgz", copy=True)
         .run_commands("cd / && tar xzf /root/bundle.tgz && mkdir -p /home/user/blender_pro/bl_user"))

GPU = os.environ.get("RENDER_GPU", "L4")

@app.function(image=image, gpu=GPU, timeout=4 * 3600, max_containers=int(os.environ.get("RENDER_MAX", "8")), retries=1)
def render(job: str):
    s, a, b = (job.split(":") + ["1", "9999"])[:3]
    out = f"/tmp/out_{s}_{a}"; os.makedirs(out, exist_ok=True); t = time.time()
    cmd = (f"BLENDER_USER_RESOURCES=/home/user/blender_pro/bl_user /opt/b53/blender-5.3.0-linux-x64/blender -b -noaudio --python-exit-code 1 "
           f"-P /home/user/kaaba_long/ep_long.py -- {out} --shot {s} --frames {a} {b} --final --res 1920 1080")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    files = sorted(glob.glob(f"{out}/{s}_*"))
    n = len([p for p in files if p.endswith(".png")])
    dev = [l for l in r.stdout.splitlines() if "device" in l.lower()][:3]
    log = f"JOB {job} rc {r.returncode} png {n} s {round(time.time() - t)} per {round((time.time() - t) / max(n, 1), 2)} {dev}\n"
    if r.returncode: log += "\n".join([l for l in (r.stdout + r.stderr).splitlines() if "Error" in l or "Traceback" in l][-15:])
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for p in files: tf.add(p, arcname=os.path.basename(p))
    return job, buf.getvalue(), log

@app.local_entrypoint()
def main(jobs: str = ""):
    jobs = jobs.split() or open("jobs.txt").read().split()
    os.makedirs("out", exist_ok=True); print("JOBS", len(jobs), flush=True)
    for res in render.map(jobs, return_exceptions=True, order_outputs=False):
        if isinstance(res, BaseException): print("JOB_FAILED", repr(res)[:300], flush=True); continue
        job, data, log = res
        print(log, flush=True)
        open(f"out/{job.replace(':', '_')}.tar", "wb").write(data)

# Modal GPU renderer for the masked-fighter cinematic passes (m1_cine_seq.py). Job: "SHOT:a:b" (film frames a..b) or
# "SHOT:list:f1,f2,..". Returns a tar of the shot folder (static passes + per-frame passes).
import io, os, json, subprocess, tarfile, time
import modal
app = modal.App("anime-render")
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("wget", "xz-utils", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libgl1", "libegl1")
         .run_commands("mkdir -p /opt/b53 && cd /opt/b53 && wget -q https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz"
                       " && tar xf blender-5.3.0-linux-x64.tar.xz && rm blender-5.3.0-linux-x64.tar.xz")
         .add_local_file("anime_bundle.tgz", "/root/anime_bundle.tgz", copy=True)
         .run_commands("cd / && tar xzf /root/anime_bundle.tgz && rm /root/anime_bundle.tgz")
         .add_local_dir("anime", "/home/user/anime/s"))          # scripts, shots.json, faces: small, change without a new bundle
GPU = os.environ.get("RENDER_GPU") or "L4"
A = "/home/user/anime"
@app.function(image=image, gpu=GPU, cpu=4, memory=24576, timeout=3 * 3600, max_containers=int(os.environ.get("RENDER_MAX", "10")), retries=1)
def render(job: str):
    shot, rng = job.split(":", 1)
    fr = rng if rng.startswith("list:") else rng.replace(":", "-")
    S = json.load(open(f"{A}/s/shots.json"))["shots"][shot]
    out = f"/tmp/{shot}_{fr.replace(':', '_').replace(',', '_')}"; t = time.time()
    cmd = (f"CINE_ANCHOR={S['anchor']} CINE_GPU=1 SHADOW_R=95 /opt/b53/blender-5.3.0-linux-x64/blender -b {A}/fight20_v8.blend -noaudio -P {A}/s/m1_cine_seq.py -- "
           f"{A}/A_m1.blend {A}/B_m1.blend {out} {fr} {S['cam']} {S['tgt']} {S['lens']} {S['sun']} 1080x1920 {A}/s/faces_all.json")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    log = f"JOB {job} rc {r.returncode} s {round(time.time() - t)}\n" + "\n".join(l for l in lines if l.startswith(("DEVICE", "CAMERA", "FRAME", "STATIC", "ALL DONE"))) + "\n"
    if r.returncode or not any(l.startswith("ALL DONE") for l in lines):
        log += "\n".join([l for l in lines if "Error" in l or "Traceback" in l][-20:]) + "\n" + "\n".join(lines[-25:])
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        if os.path.isdir(out): tf.add(out, arcname=os.path.basename(out))
    return job, buf.getvalue(), log
@app.local_entrypoint()
def main(jobs: str = ""):
    jobs = jobs.split() or open("anime_jobs.txt").read().split()
    os.makedirs("out", exist_ok=True); print("JOBS", len(jobs), flush=True)
    tag = os.environ.get("RELEASE_TAG", "")
    for res in render.map(jobs, return_exceptions=True, order_outputs=False):
        if isinstance(res, BaseException): print("JOB_FAILED", repr(res)[:300], flush=True); continue
        job, data, log = res
        print(log, flush=True)
        name = f"{job.replace(':', '_').replace(',', '-')}.tar"; open(f"out/{name}", "wb").write(data)
        open("index.txt", "a").write(name + "\n")
        if tag:
            for k in range(3):
                u = subprocess.run(["gh", "release", "upload", tag, f"out/{name}", "--clobber"], capture_output=True, text=True)
                if u.returncode == 0: os.remove(f"out/{name}"); break
                print("UPLOAD_RETRY", name, u.stderr[-200:], flush=True); time.sleep(5)

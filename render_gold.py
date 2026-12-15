# Render frames of the gold Short on Modal GPUs. Each job "SHOT:a:b" renders the shot's local frames a..b (0-based) and returns a tar of
# f_%05d.png (global numbering, from the set script) plus a log line with the time per frame.
import io, os, glob, json, subprocess, tarfile, time
import modal

app = modal.App("gold-render")
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("wget", "xz-utils", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libgl1", "libegl1")
         .run_commands("mkdir -p /opt/b53 && cd /opt/b53 && wget -q https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz"
                       " && tar xf blender-5.3.0-linux-x64.tar.xz && rm blender-5.3.0-linux-x64.tar.xz")
         .add_local_file("gold_bundle.tgz", "/root/gold_bundle.tgz", copy=True)
         .run_commands("cd / && tar xzf /root/gold_bundle.tgz && rm /root/gold_bundle.tgz && mkdir -p /home/user/blender_pro/bl_user"))

GPU = os.environ.get("RENDER_GPU") or "L4"
B = "/home/user/gold/build"


@app.function(image=image, gpu=GPU, cpu=4, memory=24576, timeout=4 * 3600, max_containers=int(os.environ.get("RENDER_MAX", "10")), retries=1)
def render(job: str):
    s, a, b = job.split(":")
    sets = {x["shot"]: x["set"] for x in json.load(open(f"{B}/shots.json"))["shots"]}
    st = sets[s]
    script = "set_exterior_b.py" if s in ("S22", "S23", "S24") else f"set_{st}.py"
    out = f"/tmp/out_{s}_{a}"; os.makedirs(out, exist_ok=True); t = time.time()
    cmd = (f"cd {B}/{st} && BLENDER_USER_RESOURCES=/home/user/blender_pro/bl_user /opt/b53/blender-5.3.0-linux-x64/blender -b -noaudio "
           f"--python-exit-code 1 -P {script} -- --shot {s} --frames {a} {b} --outdir {out}")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    files = sorted(glob.glob(f"{out}/f_*.png"))
    lines = (r.stdout + r.stderr).splitlines()
    dev = [l for l in lines if "render_presets: device" in l][:1]
    fr = [l for l in lines if l.startswith("FRAME ")]
    log = (f"JOB {job} rc {r.returncode} png {len(files)} s {round(time.time() - t)} {dev}\n" + "\n".join(fr) + "\n")
    if r.returncode or len(files) != int(b) - int(a) + 1:
        log += "\n".join([l for l in lines if "Error" in l or "Traceback" in l or "error" in l][-20:]) + "\n" + "\n".join(lines[-15:])
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for p in files: tf.add(p, arcname=os.path.basename(p))
    return job, buf.getvalue(), log


@app.local_entrypoint()
def main(jobs: str = ""):
    jobs = jobs.split() or open("gold_jobs.txt").read().split()
    os.makedirs("out", exist_ok=True); print("JOBS", len(jobs), flush=True)
    tag = os.environ.get("RELEASE_TAG", "")                # each tar is uploaded to the run's draft release as soon as it arrives, then removed
    for res in render.map(jobs, return_exceptions=True, order_outputs=False):
        if isinstance(res, BaseException): print("JOB_FAILED", repr(res)[:300], flush=True); continue
        job, data, log = res
        print(log, flush=True)
        name = f"{job.replace(':', '_')}.tar"; open(f"out/{name}", "wb").write(data)
        open("index.txt", "a").write(name + "\n")
        if tag:
            for k in range(3):
                u = subprocess.run(["gh", "release", "upload", tag, f"out/{name}", "--clobber"], capture_output=True, text=True)
                if u.returncode == 0: os.remove(f"out/{name}"); break
                print("UPLOAD_RETRY", name, u.stderr[-200:], flush=True); time.sleep(5)

# -*- coding: utf-8 -*-
"""NCM Unlocker API 端到端测试（模拟前端真实调用路径）"""
import json, os, subprocess, sys, time, urllib.request, urllib.error, urllib.parse

BASE = None
HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, "..", "cloudmusic", "samples")
REF = os.path.join(HERE, "..", "cloudmusic")

def start_server():
    """启动 app.py 子进程（无界面模式），等健康检查通过"""
    port = os.environ.get("TEST_PORT", "8791")
    env = dict(os.environ, NCM_NO_UI="1", NCM_PORT=port, NCM_NO_REUSE="1")
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "app.py")],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    for _ in range(40):
        time.sleep(0.4)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
                if json.loads(r.read()).get("app") == "ncm-unlocker":
                    return p
        except Exception:
            pass
    p.kill()
    raise RuntimeError("服务启动失败")

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return r.status, r.read(), dict(r.headers)

OUTDIR = os.path.join(HERE, "_test_out")


def post_file(name, body, target="original"):
    os.makedirs(OUTDIR, exist_ok=True)
    req = urllib.request.Request(BASE + "/api/decrypt?target=" + urllib.parse.quote(target)
                                 + "&name=" + urllib.parse.quote(name)
                                 + "&outdir=" + urllib.parse.quote(OUTDIR)
                                 + "&overwrite=1",
                                 data=body, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read()), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), dict(e.headers)

TARGET = "original"
PASS = FAIL = 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  ✓ {name} {detail}")
    else: FAIL += 1; print(f"  ✗ {name} {detail}")

def main():
    global BASE
    p = start_server()
    BASE = "http://127.0.0.1:" + os.environ.get("TEST_PORT", "8791")
    try:
        print("[1] 静态资源 + 信息接口")
        st, body, _ = get("/")
        check("GET / (index.html)", st == 200 and b"NCM Unlocker" in body)
        st, body, _ = get("/style.css"); check("GET /style.css", st == 200)
        st, body, _ = get("/app.js"); check("GET /app.js", st == 200)
        st, body, _ = get("/api/info")
        info = json.loads(body)
        check("GET /api/info", st == 200 and info["ffmpeg"] is True
              and bool(info.get("default_dir")), f"ffmpeg={info['ffmpeg']} default_dir={info.get('default_dir')}")

        have_samples = os.path.isdir(SAMPLES)
        print("[2] 5 样本纯离线解密（target=original，与独立验证输出逐字节对比）")
        if not have_samples:
            print("  SKIP: 未找到样本目录（克隆仓库后无样本属正常现象）")
        refs = {} if not have_samples else {
            "孙燕姿 - 我怀念的.ncm": "offline_我怀念的.mp3",
            "刘大拿 - 失语者.ncm": "offline_失语者.mp3",
            "Jada Facer,Kyson Facer - A Thousand Years.ncm": "offline_ATHousandYears.mp3",
            "Sufjan Stevens - Visions of Gideon.ncm": "offline_Visions.mp3",
            "天弦唱片,天利音乐,龙猫乐队 - Summer (《菊次郎的夏天》电影主题曲斯坦威钢琴版).ncm": "offline_Summer.mp3",
        }
        for ncm, ref in refs.items():
            fp = os.path.join(SAMPLES, ncm)
            refp = os.path.join(REF, ref)
            if not (os.path.exists(fp) and os.path.exists(refp)):
                print(f"  SKIP {ncm[:24]}: 缺样本或参考文件")
                continue
            body_in = open(fp, "rb").read()
            st, j, hdr = post_file(ncm, body_in, "original")
            refb = open(refp, "rb").read()
            written = open(j["path"], "rb").read() if st == 200 and j.get("path") else b""
            check(ncm[:24], st == 200 and j.get("ok") and written == refb,
                  f"输出={j.get('name')} 格式={j.get('src_fmt')} 大小={j.get('size')} 落盘一致={written == refb}")

        print("[3] 格式转换 (target=flac / wav)")
        sample3 = os.path.join(SAMPLES, "刘大拿 - 失语者.ncm")
        ff_ok = json.loads(get("/api/info")[1])["ffmpeg"]
        for tgt in (("flac", "wav") if (os.path.exists(sample3) and ff_ok) else ()):
            body_in = open(sample3, "rb").read()
            st, j, hdr = post_file("失语者.ncm", body_in, tgt)
            tmp = j.get("path", "")
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=format_name",
                                "-of", "csv=p=0", tmp], capture_output=True, text=True) if tmp else \
                subprocess.run(["true"], capture_output=True)
            fmt = r.stdout.strip()
            expect = {"flac": "flac", "wav": "wav"}[tgt]
            check(f"转码 {tgt}", st == 200 and fmt == expect, f"ffprobe={fmt} 大小={j.get('size')}")
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
        if not (os.path.exists(sample3) and ff_ok):
            print(f"  SKIP: 转码测试跳过（样本存在={os.path.exists(sample3)} ffmpeg={ff_ok}）")

        print("[4] 错误处理")
        st, j, _ = post_file("假文件.ncm", b"this is not an ncm file at all!!!!", "original")
        check("非法文件 → 422+中文错误", st == 422 and "error" in j, j.get("error", "")[:40])
        st, j, _ = post_file("空.ncm", b"", "original")
        check("空文件 → 400", st == 400)

        print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
        return 1 if FAIL else 0
    finally:
        p.kill()

if __name__ == "__main__":
    sys.exit(main())
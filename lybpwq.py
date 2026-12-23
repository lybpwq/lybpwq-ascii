#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# lybpwq · 流式 ASCII 播放器 v17（2026-11-28 定稿 · 单文件自装）
#
# 画面尺寸 / 颜色 / 比例 / 参数 一律不变，只动「速度」。
#
# ⭐ 流畅度：--flow=1~100
#   1   = 原画质（默认，一点都不降，跟以前一模一样）
#   100 = 本机能跑到的最顺（颜色合并到极限 + 差别很小的行不再重画）
#   四种画法都吃这个旋钮：代码黑白、代码彩色、色块黑白、色块彩色
#
# v10：灰度渲染改 bytes.translate 查表（整行 C 级）、每帧一次 os.write、
#      丢帧一次读大块、新增 --bench、修 --auto 的 step 隐患
# v11：行级差分（没变的行不重写）+ 行尾裁空格
# v12：彩色也走行行差分 + --color-thresh
# v13：四种画法统一走行级 + 一个「流畅度」旋钮 --flow=1~100
# v14：不再默认改终端模式（按 ESC/CTRL/方向键失灵的根因），退出时清输入缓冲；
#      想强制问列数用 --probe-cols
# v15：删掉「差别小的行不重画」那种假优化（它会骗出假帧率、画面其实不动）
# v16：流畅度 = 同尺寸下降低信息量——彩色合并颜色、黑白降低灰度档位；
#      尺寸和比例永远不变（--fit 需显式才缩）；bench 加进度点与 12 秒上限
# v17：安装脚本并进来自——python3 播放器.py --install 一条搞定，不再需要 .sh
#
# 用法：
#   python3 播放器.py 视频.mp4 [帧率] [列数] [--flow=1~100] [--no-color] \
#       [--truecolor] [--hd] [--speed=50] [--height=50] [--max-cols=200] \
#       [--once=N] [--bench=40] [--scan]

import os
import shutil
import subprocess
import sys
import time

CHARS = " .:-=+*#%@"
NC = len(CHARS) - 1
CHARB = [c.encode() for c in CHARS]
# 灰度值 → 字符：CHARS 全是 ASCII 单字节，正好能塞进 bytes.translate 的一对一表
GRAY_TBL = "".join(CHARS[v * NC // 255] for v in range(256)).encode()
_GRAY_TBL_CACHE = {}


def gray_table(levels):
    """亮度 0~255 → 字符，levels 档（10=原画质，2=只剩 ' ' 和 '@'）"""
    levels = max(2, min(len(CHARS), int(levels)))
    if levels >= len(CHARS):
        return GRAY_TBL
    t = _GRAY_TBL_CACHE.get(levels)
    if t is None:
        t = "".join(CHARS[v * levels // 256] for v in range(256)).encode()
        _GRAY_TBL_CACHE[levels] = t
    return t
LUMT = [v * NC // 255 for v in range(256)]          # 亮度 → 字符下标
C256R = [v * 5 // 255 for v in range(256)]          # 8bit → 0~5 级

HALF = "\u2580".encode()
ESCB = [b"\033[48;5;%dm" % i for i in range(256)]
ESC256 = [b"\033[38;5;%dm" % i for i in range(256)]
ESC24 = {}

def die(msg):
    sys.stderr.write("[×] " + msg + "\n")
    sys.exit(1)

def probe_size(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
            stderr=subprocess.DEVNULL, timeout=20).decode().strip()
        parts = out.splitlines()[0].replace(",", " ").split()
        return int(parts[0]), int(parts[1])
    except Exception:
        return 16, 9

def probe_info(path):
    """给 bench 用的源信息：编码、分辨率、帧率、码率"""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name,width,height,avg_frame_rate,pix_fmt",
             "-show_entries", "format=bit_rate,duration",
             "-of", "default=nw=1", path],
            stderr=subprocess.DEVNULL, timeout=20).decode()
        return " | ".join(l.strip() for l in out.splitlines() if l.strip())
    except Exception:
        return "（ffprobe 读不到源信息）"

def esc24(r, g, b):
    key = (r << 16) | (g << 8) | b
    e = ESC24.get(key)
    if e is None:
        e = b"\033[38;2;%d;%d;%dm" % (r, g, b)
        if len(ESC24) < 30000:
            ESC24[key] = e
    return e


def render(buf, W, H, gray_mode, truecolor):
    """一帧像素 → ANSI 字节串；同色合并，只发必要指令。"""
    if gray_mode:
        # v10：整行 translate，C 级，快 30~100 倍
        rows = [buf[y * W:(y + 1) * W].translate(GRAY_TBL) for y in range(H)]
        return b"\033[H" + b"\n".join(rows)

    step = 3
    rows = []
    for y in range(H):
        base = y * W * step
        parts = []
        run = []
        last = None
        for x in range(W):
            i = base + x * step
            r = buf[i]
            g = buf[i + 1]
            b = buf[i + 2]
            lum = (r * 299 + g * 587 + b * 114) // 1000
            if truecolor:
                code = (r, g, b)
            else:
                code = 16 + 36 * C256R[r] + 6 * C256R[g] + C256R[b]
            if code != last:
                if run:
                    parts.append(b"".join(run))
                    run = []
                parts.append(esc24(r, g, b) if truecolor else ESC256[code])
                last = code
            run.append(CHARB[LUMT[lum]])
        if run:
            parts.append(b"".join(run))
        rows.append(b"".join(parts) + b"\033[0m\033[K")
    return b"\033[H" + b"\n".join(rows)


GRAY_BLOCKS = ["\u2588".encode(), "\u2593".encode(), "\u2592".encode(),
               "\u2591".encode(), b" "]


def render_hd_gray_lines(buf, W, H, levels=5):
    """黑白色块（行级）：上下两像素取平均亮度。levels 越小块越糙。"""
    levels = max(2, min(5, int(levels)))
    rows = []
    for y in range(H):
        base = y * 2 * W * 3
        parts = []
        blk = GRAY_BLOCKS
        for x in range(W):
            i = base + x * 3
            j = i + W * 3
            l1 = (buf[i] * 299 + buf[i + 1] * 587 + buf[i + 2] * 114) // 1000
            l2 = (buf[j] * 299 + buf[j + 1] * 587 + buf[j + 2] * 114) // 1000
            lum = (l1 + l2) // 2
            idx = 4 - lum * 5 // 256
            if levels < 5:
                idx = min(levels - 1, idx * levels // 5)
            parts.append(blk[idx])
        rows.append(b"".join(parts) + b"\033[K")
    return rows


def render_hd_gray(buf, W, H):
    return b"\033[H" + b"\n".join(render_hd_gray_lines(buf, W, H))


def render_hd_lines(buf, W, H, thresh=0):
    """色块彩色（行级）：上像素做前景、下像素做背景，字符 ▀。
    thresh>0 时，前景/背景颜色都在 thresh 内就沿用上一个颜色指令。"""
    rows = []
    stride = W * 3
    for y in range(H):
        base = y * W * 6
        parts = []
        run = 0
        last = None
        lf0 = lf1 = lf2 = -999
        lb0 = lb1 = lb2 = -999
        for x in range(W):
            i = base + x * 3
            r0, g0, b0 = buf[i], buf[i + 1], buf[i + 2]
            f = 16 + 36 * C256R[r0] + 6 * C256R[g0] + C256R[b0]
            j = i + stride
            r1, g1, b1 = buf[j], buf[j + 1], buf[j + 2]
            bg = 16 + 36 * C256R[r1] + 6 * C256R[g1] + C256R[b1]
            key = (f, bg)
            send = key != last
            if send and thresh and last is not None:
                if (abs(r0 - lf0) <= thresh and abs(g0 - lf1) <= thresh and abs(b0 - lf2) <= thresh
                        and abs(r1 - lb0) <= thresh and abs(g1 - lb1) <= thresh and abs(b1 - lb2) <= thresh):
                    send = False
            if send:
                if run:
                    parts.append(HALF * run)
                    run = 0
                parts.append(ESC256[f])
                parts.append(ESCB[bg])
                last = key
                lf0, lf1, lf2 = r0, g0, b0
                lb0, lb1, lb2 = r1, g1, b1
            run += 1
        if run:
            parts.append(HALF * run)
        rows.append(b"".join(parts) + b"\033[0m\033[K")
    return rows


def render_hd(buf, W, H, thresh=0):
    return b"\033[H" + b"\n".join(render_hd_lines(buf, W, H, thresh))


def draw(buf, W, H, hd_mode, gray_mode, truecolor):
    if hd_mode and gray_mode:
        return render_hd_gray(buf, W, H)
    if hd_mode:
        return render_hd(buf, W, H)
    return render(buf, W, H, gray_mode, truecolor)


def render_lines_color(buf, W, H, truecolor, thresh=0):
    """彩色代码字符（行级）。thresh>0 时，与上一个颜色差都在 thresh 内的格子
    沿用它，不再发新的颜色指令。"""
    step = 3
    rows = []
    for y in range(H):
        base = y * W * step
        parts = []
        run = []
        last = None
        lr = lg = lb = -999
        for x in range(W):
            i = base + x * step
            r = buf[i]
            g = buf[i + 1]
            b = buf[i + 2]
            lum = (r * 299 + g * 587 + b * 114) // 1000
            if truecolor:
                code = (r, g, b)
            else:
                code = 16 + 36 * C256R[r] + 6 * C256R[g] + C256R[b]
            send = code != last
            if send and thresh and last is not None:
                if abs(r - lr) <= thresh and abs(g - lg) <= thresh and abs(b - lb) <= thresh:
                    send = False
            if send:
                if run:
                    parts.append(b"".join(run))
                    run = []
                parts.append(esc24(r, g, b) if truecolor else ESC256[code])
                last = code
                lr, lg, lb = r, g, b
            run.append(CHARB[LUMT[lum]])
        if run:
            parts.append(b"".join(run))
        rows.append(b"".join(parts) + b"\033[0m\033[K")
    return rows


def render_lines(buf, W, H, levels=10):
    """灰度代码字符（行级）：整行 translate，行尾空格裁掉。levels 越小越糊。"""
    tbl = gray_table(levels)
    return [buf[y * W:(y + 1) * W].translate(tbl).rstrip(b" ") for y in range(H)]


def frame_lines(buf, W, H, hd_mode, gray_mode, truecolor, thresh, levels=10):
    """四种画法统一出行：色块黑白 / 色块彩色 / 代码黑白 / 代码彩色"""
    if hd_mode and gray_mode:
        return render_hd_gray_lines(buf, W, H, levels)
    if hd_mode:
        return render_hd_lines(buf, W, H, thresh)
    if gray_mode:
        return render_lines(buf, W, H, levels)
    return render_lines_color(buf, W, H, truecolor, thresh)


def row_diff_ratio(a, b):
    """两行有多少比例不同（0~1），用来判断「值不值得重画这一行」"""
    if a == b:
        return 0.0
    la, lb = len(a), len(b)
    n = la if la < lb else lb
    d = abs(la - lb)
    for i in range(n):
        if a[i] != b[i]:
            d += 1
    m = la if la > lb else lb
    return d / float(m or 1)


def emit_lines(lines, prev, tol):
    """整帧打包：上一帧相同的行不重写；tol>0 时「差别很小」的行也不重写（流畅度用）"""
    out = [b"\033[H"]
    n = len(lines)
    for i, ln in enumerate(lines):
        need = prev is None
        if not need:
            p = prev[i]
            if tol <= 0:
                need = ln != p
            else:
                need = row_diff_ratio(p, ln) > tol
        if need:
            out.append(ln)
            if not ln.endswith(b"\033[K"):
                out.append(b"\033[K")
        if i + 1 < n:
            out.append(b"\n")
    return b"".join(out)


def trim_lines(lines):
    return [ln.rstrip(b" ") for ln in lines]


def write_all(fd, data):
    """一次写出整帧；内核会分片，但系统调用次数比 flush 少得多"""
    mv = memoryview(data)
    n = len(mv)
    while n > 0:
        k = os.write(fd, mv)
        if k <= 0:
            break
        mv = mv[k:]
        n -= k


def real_cols(timeout=0.6):
    """问终端：你现在到底有多少列（终端自报的 COLUMNS 可能不准）"""
    try:
        import select
        import termios
        import tty
        fd = sys.stdin.fileno()
        if not os.isatty(fd):
            return None
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            sys.stdout.write("\033[s\033[999C\033[6n")
            sys.stdout.flush()
            buf = b""
            end = time.time() + timeout
            while time.time() < end:
                r, _, _ = select.select([fd], [], [], 0.05)
                if r:
                    buf += os.read(fd, 64)
                    if b"R" in buf:
                        break
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            except Exception:
                pass
            try:
                # 关键：把没读干净的终端回复（ESC[...R 的残片）清掉，
                # 否则它会留在输入缓冲里，把后面按的键吃掉
                termios.tcflush(fd, termios.TCIFLUSH)
            except Exception:
                pass
            sys.stdout.write("\033[u")
            sys.stdout.flush()
        import re
        m = re.search(rb"\x1b\[(\d+);(\d+)R", buf)
        if m:
            return int(m.group(2))
    except Exception:
        return None
    return None


def do_install():
    """自装：把本文件复制进 Termux，并生成 ascii / ascii-hd / ascii-live 三个命令。
    用法（在 Termux 里）：python3 播放器.py --install"""
    prefix = os.environ.get("PREFIX", "")
    termux = bool(prefix) and "com.termux" in prefix and os.path.isdir(os.path.join(prefix, "bin"))
    if termux:
        bin_dir = os.path.join(prefix, "bin")
        share = os.path.join(prefix, "share", "lybpwq")
        shebang = "#!/data/data/com.termux/files/usr/bin/bash"
    elif os.name == "posix":
        home = os.path.expanduser("~")
        bin_dir = os.path.join(home, ".local", "bin")
        share = os.path.join(home, ".local", "share", "lybpwq")
        shebang = "#!/usr/bin/env bash"
    else:
        die("自动安装支持 Termux / Linux / macOS。Windows 直接跑：python 播放器.py 视频.mp4")
    if not os.path.isdir(bin_dir):
        try:
            os.makedirs(bin_dir, exist_ok=True)
        except Exception as e:
            die("建 %s 失败：%s" % (bin_dir, e))
    for c in ("ffmpeg", "ffprobe"):
        if not shutil.which(c):
            sys.stderr.write("[!] 没找到 %s，先跑：pkg install ffmpeg\n" % c)
    try:
        os.makedirs(share, exist_ok=True)
    except Exception as e:
        die("建目录失败：%s" % e)
    src = os.path.abspath(__file__)
    dst = os.path.join(share, "播放器.py")
    if os.path.abspath(dst) != src:
        try:
            shutil.copyfile(src, dst)
        except Exception as e:
            die("复制失败：%s" % e)
    try:
        os.chmod(dst, 0o644)
    except Exception:
        pass
    pybin = sys.executable or "python3"
    made = []
    for name, extra in (("ascii", ""), ("ascii-hd", " --hd"), ("ascii-live", "")):
        path = os.path.join(bin_dir, name)
        body = ('%s\n'
                'export ASCII_CMD="%s $*"\n'
                'exec "%s" "%s/播放器.py" "$@"%s\n'
                % (shebang, name, pybin, share, extra))
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
            os.chmod(path, 0o755)
            made.append(name)
        except Exception as e:
            sys.stderr.write("[!] 写 %s 失败：%s\n" % (name, e))
    print("[√] 已装到 %s" % dst)
    print("[√] 已生成命令：%s" % (" / ".join(made) if made else "（失败）"))
    print()
    print("怎么用：")
    print('  ascii    "视频.mp4"                 彩色、铺满、30帧')
    print('  ascii    "视频.mp4" 20 --no-color   代码黑白')
    print('  ascii-hd "视频.mp4" 20              色块彩色')
    print('  ascii-hd "视频.mp4" 20 --no-color   色块黑白')
    print()
    print("  ── 三个旋钮 ──")
    print("  速度：--speed=50     1=很慢，50=原速，100=12倍")
    print("  高度：--height=50    1=极高，50=原比例，100=极扁")
    print("  流畅度：--flow=1     1=原画质（尺寸颜色都不动）")
    print("                      1~79 只合并颜色")
    print("                      80~100 会缩小画面换帧率（加 --no-fit 可关）")
    print()
    print("  调试：--bench=20 测速｜--scan 各尺寸帧率｜--once=10 只画10帧")
    print("  想停：Ctrl+C")


def main():
    saved = None
    try:
        import termios
        if os.isatty(sys.stdin.fileno()):
            saved = termios.tcgetattr(sys.stdin.fileno())
    except Exception:
        saved = None

    argv = sys.argv[1:]
    if "--install" in argv:
        do_install()
        return
    if not argv:
        die("用法: 播放器.py 视频.mp4 [帧率] [列数] [--flow=N] [--no-color] "
            "[--hd] [--speed=50] [--height=50] [--bench=40] [--scan]\n"
            "      播放器.py --install   （在 Termux 里装成 ascii / ascii-hd 命令）")

    opts = [a for a in argv if a.startswith("--")]
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        die("缺视频路径")

    video = args[0]
    if not os.path.isfile(video):
        die("文件不存在: " + video)

    fps = float(args[1]) if len(args) > 1 else 30.0
    if fps <= 0:
        fps = 30.0
    want_w = int(args[2]) if len(args) > 2 else 0

    IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".jfif")
    is_image = os.path.splitext(video)[1].lower() in IMG_EXT
    keep_display = is_image or "--keep" in opts

    gray_mode = "--no-color" in opts
    truecolor = "--truecolor" in opts
    auto_mode = "--auto" in opts
    hd_mode = "--hd" in opts
    audio_on = "--no-audio" not in opts
    once = 0
    bench_n = 0
    scan_mode = False
    color_thresh = 0
    color_thresh_given = False
    flow = 1
    for o in opts:
        if o.startswith("--once="):
            try:
                once = int(o.split("=", 1)[1])
            except ValueError:
                pass
        elif o == "--bench":
            bench_n = 40
        elif o.startswith("--bench="):
            try:
                bench_n = max(5, int(o.split("=", 1)[1]))
            except ValueError:
                bench_n = 40
        elif o == "--scan":
            scan_mode = True
        elif o.startswith("--color-thresh="):
            try:
                color_thresh = max(0, min(96, int(o.split("=", 1)[1])))
                color_thresh_given = True
            except ValueError:
                pass
        elif o.startswith("--flow=") or o.startswith("--smooth="):
            try:
                flow = max(1, min(100, int(o.split("=", 1)[1])))
            except ValueError:
                pass

    char_aspect = 2.0
    speed_knob = 50
    height_knob = 50
    max_cols = 0
    for o in opts:
        if o.startswith("--aspect="):
            try:
                char_aspect = float(o.split("=", 1)[1])
            except ValueError:
                pass
        elif o.startswith("--speed="):
            try:
                speed_knob = max(1, min(100, int(o.split("=", 1)[1])))
            except ValueError:
                pass
        elif o.startswith("--height="):
            try:
                height_knob = max(1, min(100, int(o.split("=", 1)[1])))
            except ValueError:
                pass
        elif o.startswith("--max-cols="):
            try:
                max_cols = int(o.split("=", 1)[1])
            except ValueError:
                pass
    aspect_given = any(o.startswith("--aspect=") for o in opts)
    if not aspect_given:      # 没手动给 --aspect，才用高度旋钮换算
        if height_knob <= 50:
            char_aspect = 0.4 + (height_knob - 1) / 49.0 * 1.6
        else:
            char_aspect = 2.0 + (height_knob - 50) / 50.0 * 6.0
    if 0 < max_cols < 40:
        max_cols = 40

    # v14：默认只用 ioctl 问窗口大小，**不碰终端模式**（改终端模式会把扩展键搞失灵）
    try:
        _ts = os.get_terminal_size(1)
        tcols, trows = _ts.columns, _ts.lines
    except Exception:
        tcols, trows = shutil.get_terminal_size((100, 40))
    detected = real_cols() if "--probe-cols" in opts else None
    if detected and 20 <= detected <= 1000 and abs(detected - tcols) <= 8:
        tcols = detected
    tcols = max(40, tcols - 4)
    max_rows = max(5, trows - 1)

    vw, vh = probe_size(video)
    if vw <= 0 or vh <= 0:
        vw, vh = 16, 9

    if speed_knob <= 50:
        speed_mult = 0.08 + (speed_knob - 1) / 49.0 * 0.92
    else:
        speed_mult = 1.0 + (speed_knob - 50) / 50.0 * 11.0

    hd_aspect = char_aspect
    col_limit = tcols

    def fit_size(cols):
        cols = min(cols, col_limit)
        c = max(20, min(int(cols), col_limit))
        h = int(round(c * (vh / float(vw)) / hd_aspect))
        if h > max_rows:
            h = max_rows
            c = int(round(h * hd_aspect * (vw / float(vh))))
            c = max(20, min(c, col_limit))
        if h < 5:
            h = 5
        return c, h

    # 像素格式与步长先定下来（v10：--auto 的试渲要用，原来这里会 NameError）
    pixfmt = "gray" if (gray_mode and not hd_mode) else "rgb24"
    step = 3 if pixfmt == "rgb24" else 1

    budget = 0.55 / fps

    if want_w > 0:
        W, H = fit_size(want_w)
        note = "手动指定"
    elif auto_mode:
        W, H = fit_size(min(tcols, max_cols))
        note = "自动缩水"
        probe = os.urandom(W * H * max(step, 2 * 3 if hd_mode else step))
        for _ in range(10):
            t0 = time.monotonic()
            draw(probe, W, H, hd_mode, gray_mode, truecolor)
            cost = time.monotonic() - t0
            if cost <= budget or W <= 40:
                break
            W, H = fit_size(int(W * 0.85))
            probe = os.urandom(W * H * max(step, 2 * 3 if hd_mode else step))
    else:
        cap = tcols - 1 if max_cols <= 0 else min(tcols - 1, max_cols)
        W, H = fit_size(cap)
        note = "铺满宽度"

    # v11：行级差分，没变的行不重写（Termux 只重绘脏行）
    line_mode = bool("--no-opt" not in opts)
    # 流畅度 1~100：1 = 原画质（默认），100 = 本机能跑到的最顺
    flow_t = (flow - 1) / 99.0
    if not color_thresh_given:
        color_thresh = int(round(flow_t * 96))     # 颜色相近就沿用上一个色码（真省钱）
    # 灰度档位：flow 越高档位越少（格子数一点不变，只是画得更糊）
    lev_code = int(round(10 - 8 * flow_t))
    lev_hd = int(round(5 - 3 * flow_t))
    levels = lev_hd if hd_mode else lev_code
    out_fd = sys.stdout.fileno() if hasattr(sys.stdout, "fileno") else 1

    def measure_cost(pay, budget_t=0.35):
        """连续写屏直到终端堵住，得到「真实」单帧成本。
        只写一两帧是测不出来的——管道缓冲会把它全吃下去。"""
        t0 = time.monotonic()
        n = 0
        while True:
            write_all(out_fd, pay)
            n += 1
            el = time.monotonic() - t0
            if el >= budget_t or n >= 300:
                break
        return (el / n) if n else 1.0

    # ---- 缩尺寸换帧率：flow 越高缩得越多（比例永远保持）----
    # 终端渲染成本 ≈ 格子数，所以缩列数才是唯一「真的」能提帧率的办法。
    # flow<80 不动；80~100 线性缩到原宽度的 50%（面积约 1/4，帧率约 4 倍）。
    if not bench_n and not scan_mode:
        if "--fit" in opts and "--no-fit" not in opts:
            _w0 = W
            _k = (flow - 80) / 20.0 if flow >= 80 else (flow - 1) / 99.0
            _k = max(0.0, min(1.0, _k))
            _scale = 1.0 - 0.6 * _k
            _w2 = max(20, int(round(_w0 * _scale)))
            if _w2 < _w0:
                W, H = fit_size(_w2)
                note += "·缩到 %d 列（原 %d，比例不变）" % (W, _w0)

    src_h = H * 2 if hd_mode else H
    if src_h % 2:
        src_h += 1
    frame_size = W * src_h * step

    # 帧率就是请求的帧率（不猜、不自动改），画不动就丢帧，时长始终正确
    eff_fps = fps
    cap_fps = 0.0

    _pre = "fps=1," if is_image else "fps=%g," % eff_fps
    base = _pre + "scale=%d:%d" % (W, src_h)
    recipes = [
        base,
        base + ":flags=neighbor,format=" + pixfmt,
        base + ",format=" + pixfmt,
        _pre + "scale=%d:%d:flags=bilinear,format=%s" % (W, src_h, pixfmt),
    ]

    # ---------------- bench：分别量解码 / 渲染 / 输出 ----------------
    if bench_n:
        sys.stderr.write("=== 测速（%d 帧）===\n" % bench_n)
        sys.stderr.write("源：%s\n" % probe_info(video))
        try:
            hw = subprocess.check_output(["ffmpeg", "-hide_banner", "-hwaccels"],
                                         stderr=subprocess.STDOUT, timeout=15).decode()
            sys.stderr.write("硬件解码：%s\n" % " / ".join(
                l.strip() for l in hw.splitlines() if l.strip() and ":" not in l[:1]))
        except Exception:
            pass
        sys.stderr.write("输出：%d 列 × %d 行｜终端列数 %d\n" % (W, H, tcols))
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", video,
               "-vf", recipes[0], "-f", "rawvideo", "-pix_fmt", pixfmt, "-"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            die("找不到 ffmpeg。先跑: pkg install ffmpeg")

        # ① 解码
        t0 = time.monotonic()
        got, last_buf = 0, b"\x00" * frame_size
        while got < bench_n:
            b = proc.stdout.read(frame_size)
            if not b or len(b) < frame_size:
                break
            last_buf = b
            got += 1
        dec_ms = (time.monotonic() - t0) / max(1, got) * 1000
        try:
            proc.kill()
        except Exception:
            pass

        # ② 渲染
        payload = draw(last_buf, W, H, hd_mode, gray_mode, truecolor)
        sys.stderr.write("每帧实际写出 %d 字节\n" % len(payload))
        t0 = time.monotonic()
        for _ in range(bench_n):
            payload = draw(last_buf, W, H, hd_mode, gray_mode, truecolor)
        ren_ms = (time.monotonic() - t0) / bench_n * 1000

        # ③ 输出（真写到终端，屏幕上会闪一阵）
        sys.stderr.write("下面开始写屏（最多写 %d 帧或 12 秒，屏幕会闪，进度点会一个个冒出来）…\n"
                         % bench_n)
        time.sleep(0.3)
        t0 = time.monotonic()
        done = 0
        while done < bench_n and (time.monotonic() - t0) < 12.0:
            write_all(out_fd, payload)
            done += 1
            sys.stderr.write(".")
            sys.stderr.flush()
        wri_ms = (time.monotonic() - t0) / max(1, done) * 1000
        sys.stderr.write("\n")
        if done < bench_n:
            sys.stderr.write("（只写完了 %d 帧就到了 12 秒上限——说明写屏太慢，数字照样准）\n" % done)
        sys.stderr.write("\033[0m\n")
        if W * H >= 40000:
            sys.stderr.write("[!] 注意：现在是 %d 列 × %d 行 = %d 格，格子太多了。\n"
                             "    手机终端一帧重画这么多格，撑死也就几帧/秒。\n"
                             "    想把帧率提上去，只能减少格子：把 Termux 字体调大、\n"
                             "    或把「最小宽度」调回默认、或加 --max-cols=140。\n"
                             % (W, H, W * H))

        total = dec_ms + ren_ms + wri_ms
        sys.stderr.write("\n--- 结果（每帧毫秒）---\n")
        sys.stderr.write("  解码 %.1f ms   → 单独能跑 %.1f 帧/秒\n" % (dec_ms, 1000.0 / max(dec_ms, .001)))
        sys.stderr.write("  渲染 %.1f ms   → 单独能跑 %.1f 帧/秒\n" % (ren_ms, 1000.0 / max(ren_ms, .001)))
        sys.stderr.write("  写屏 %.1f ms   → 单独能跑 %.1f 帧/秒\n" % (wri_ms, 1000.0 / max(wri_ms, .001)))
        sys.stderr.write("  合计 %.1f ms → 上限 %.1f 帧/秒（目标 %g 帧/秒）\n"
                         % (total, 1000.0 / max(total, .001), fps))
        worst = max((dec_ms, "解码"), (ren_ms, "渲染"), (wri_ms, "写屏"))
        sys.stderr.write("  最大的一块：%s（%.1f ms）\n" % (worst[1], worst[0]))
        if total > 1000.0 / fps:
            sys.stderr.write("  ⇒ 达不到目标帧率，差在 %s。\n" % worst[1])
            if worst[1] == "写屏":
                sys.stderr.write("  （写屏＝终端渲染。想看各尺寸能跑多少，加 --scan）\n")
        else:
            sys.stderr.write("  ⇒ 够跑满 %g 帧/秒。\n" % fps)
        return

    if scan_mode:
        ratios = [1.0, 0.88, 0.76, 0.64, 0.52, 0.42]
        sys.stderr.write("=== 尺寸扫描（每档写 6 帧真写屏）===\n")
        sys.stderr.write("终端列数 %d｜屏幕行数上限 %d｜灰度=%s hd=%s\n"
                         % (tcols, max_rows, gray_mode, hd_mode))
        sys.stderr.write("%-6s %-6s %-10s %-10s %-9s\n"
                         % ("列数", "行数", "每帧字节", "耗时ms", "可达fps"))
        best = None
        for r in ratios:
            c, h = fit_size(max(20, int(col_limit * r)))
            sh = h * 2 if hd_mode else h
            fsz = c * sh * step
            buf = os.urandom(fsz)
            try:
                if gray_mode and not hd_mode and not hd_mode:
                    pre = pack_lines(render_lines(buf, c, h), None)
                else:
                    pre = draw(buf, c, h, hd_mode, gray_mode, truecolor)
            except Exception:
                continue
            t0 = time.monotonic()
            for _ in range(6):
                write_all(out_fd, pre)
            ms = (time.monotonic() - t0) / 6 * 1000
            fps_cap = 1000.0 / max(ms, .001)
            sys.stderr.write("%-6d %-6d %-10d %-10.1f %-9.1f\n"
                             % (c, h, len(pre), ms, fps_cap))
            if best is None or (c > best[0] and fps_cap >= fps):
                best = (c, h, ms, fps_cap)
        sys.stderr.write("\n想要 %g 帧/秒就选「可达fps」那列 ≥ %g 的最大列数。\n"
                         % (fps, fps))
        sys.stderr.write("例：ascii 视频.mp4 %g --no-color --max-cols=<那个列数>\n" % fps)
        return

    def run_once(vf, errlog_path):
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", video,
               "-vf", vf, "-f", "rawvideo", "-pix_fmt", pixfmt, "-"]
        try:
            fh = open(errlog_path, "wb")
        except Exception:
            fh = None
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=(fh if fh else subprocess.DEVNULL))
        except FileNotFoundError:
            die("找不到 ffmpeg。先跑: pkg install ffmpeg")

        start = None
        idx = 0
        shown = 0
        spend = 0.0
        prev_lines = None
        try:
            while True:
                buf = proc.stdout.read(frame_size)
                if not buf or len(buf) < frame_size:
                    break
                now = time.monotonic()
                if start is None:
                    start = now
                    sys.stderr.write("开始播放：%d 列 × %d 行（%s）｜帧率 %g｜速度 %.2f×｜"
                                     "终端列数 %d｜原始 %d×%d｜hd=%s｜流畅度 %d%s\n"
                                     % (W, H, note, eff_fps, speed_mult, tcols, vw, vh,
                                        hd_mode, flow,
                                        ("｜灰度档位 %d" % levels if (gray_mode or hd_mode) else "")))
                    sys.stderr.flush()
                rate = eff_fps * speed_mult
                target_t = idx / rate if rate > 0 else 0
                elapsed = now - start
                if elapsed < target_t:
                    time.sleep(target_t - elapsed)
                    now = time.monotonic()
                    elapsed = now - start
                # ② 晚了就丢帧：一次读掉一大块，不再逐帧空转
                expected = int(elapsed * rate)
                if idx < expected - 1:
                    skip = min(expected - 1 - idx, 600)
                    got = proc.stdout.read(frame_size * skip)
                    if not got or len(got) < frame_size * skip:
                        break
                    idx += skip
                    continue
                if once:
                    payload_dbg = draw(buf, W, H, hd_mode, gray_mode, truecolor)
                    first = payload_dbg.split(b"\n")[0]
                    try:
                        nchar = len(first.decode("utf-8", "ignore"))
                    except Exception:
                        nchar = -1
                    sys.stderr.write("调试：W=%d H=%d 首行字符数≈%d 首行字节=%d\n"
                                     % (W, H, nchar, len(first)))
                t_draw = time.monotonic()
                if line_mode:
                    lines = frame_lines(buf, W, H, hd_mode, gray_mode, truecolor,
                                        color_thresh, levels)
                    payload = emit_lines(lines, prev_lines, 0)
                    prev_lines = lines
                else:
                    payload = draw(buf, W, H, hd_mode, gray_mode, truecolor)
                write_all(out_fd, payload)
                spend += time.monotonic() - t_draw
                shown += 1
                idx += 1
                if once and shown >= once:
                    break
        except KeyboardInterrupt:
            proc.kill()
            raise
        finally:
            try:
                proc.kill()
            except Exception:
                pass
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        return idx, shown, cmd, spend

    # 找一个能写的日志位置
    tmpdir = None
    for d in (os.environ.get("TMPDIR"), os.path.join(os.environ.get("PREFIX", ""), "tmp"),
              os.getcwd(), "/tmp"):
        if d and os.path.isdir(d):
            try:
                t = os.path.join(d, ".w")
                open(t, "wb").close()
                os.unlink(t)
                tmpdir = d
                break
            except Exception:
                continue
    if tmpdir is None:
        tmpdir = os.getcwd()
    errlog = os.path.join(tmpdir, ".lybpwq-ascii.log")

    audio_proc = None
    audio_note = "关闭（--no-audio）"
    if audio_on:
        for exe, player in (("ffplay", "ffplay"), ("mpv", "mpv")):
            exe_path = shutil.which(exe)
            if not exe_path:
                continue
            try:
                if player == "ffplay":
                    cmd_a = [exe_path, "-nodisp", "-autoexit", "-loglevel", "quiet", "-i", video]
                else:
                    cmd_a = [exe_path, "--no-video", "--really-quiet", video]
                audio_proc = subprocess.Popen(cmd_a, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)
                audio_note = "用 " + player + " 播放"
                break
            except Exception:
                audio_proc = None
        if audio_proc is None:
            audio_note = "没找到 ffplay/mpv，本次无声（pkg install mpv）"

    try:
        os.write(out_fd, b"\033[2J\033[H\033[?25l")
    except Exception:
        pass

    total_idx = 0
    total_shown = 0
    total_spend = 0.0
    try:
        for attempt, vf in enumerate(recipes):
            if attempt:
                sys.stderr.write("换一种写法重试（第 %d 种）…\n" % (attempt + 1))
            idx, shown, used, spend = run_once(vf, errlog)
            total_idx += idx
            total_shown += shown
            total_spend += spend
            if idx > 0:
                break
            sys.stderr.write("[!] 这种写法一帧都没出来（第 %d 种）\n" % (attempt + 1))
            try:
                with open(errlog, "rb") as f:
                    tail = f.read().decode("utf-8", "ignore").strip().splitlines()[-6:]
                for line in tail:
                    sys.stderr.write("    " + line + "\n")
            except Exception:
                pass
    finally:
        if keep_display:
            try:
                os.write(out_fd, b"\033[%d;1H\033[0m\033[?25h\n" % (H + 1))
            except Exception:
                pass
        else:
            try:
                os.write(out_fd, b"\033[0m\033[?25h\033[2J\033[H\n")
            except Exception:
                pass
        if saved is not None:
            try:
                import termios
                fd0 = sys.stdin.fileno()
                termios.tcsetattr(fd0, termios.TCSANOW, saved)
                termios.tcflush(fd0, termios.TCIFLUSH)
            except Exception:
                pass
        try:
            os.system("stty sane 2>/dev/null; stty echo icanon isig 2>/dev/null")
        except Exception:
            pass
        if audio_proc is not None:
            try:
                audio_proc.terminate()
            except Exception:
                pass
        sys.stderr.write("\n声音：%s\n" % audio_note)
        try:
            cmdline = os.environ.get("ASCII_CMD") or (" ".join(sys.argv))
        except Exception:
            cmdline = ""
        sys.stderr.write("本次命令：%s\n" % cmdline)
        if once:
            sys.stderr.write("调试：W=%d H=%d 终端列数=%d hd=%s gray=%s\n"
                             % (W, H, tcols, hd_mode, gray_mode))
        if total_idx == 0:
            sys.stderr.write("\n[×] 四种写法都没出帧，日志：%s\n" % errlog)
        else:
            dur = total_idx / (fps * speed_mult) if fps * speed_mult > 0 else 0
            avg_fps = total_shown / dur if dur > 0 else 0
            per = (total_spend / total_shown * 1000) if total_shown else 0
            sys.stderr.write("\n播完：共 %d 帧，实际画 %d 帧（其余为追进度丢弃）｜流畅度 %d\n"
                             % (total_idx, total_shown, flow))
            sys.stderr.write("实画帧率 %.1f 帧/秒｜每帧渲染+写屏平均 %.1f ms｜"
                             "画满 %g 帧/秒需要 ≤ %.0f ms\n"
                             % (avg_fps, per, fps, 1000.0 / fps))
            if per > 1000.0 / fps:
                sys.stderr.write("⇒ 慢在渲染+写屏（终端这边），想更顺就跑：\n"
                                 "   ascii 视频.mp4 %g --no-color --bench\n"
                                 "   看「解码 / 渲染 / 写屏」哪一块最大。\n" % fps)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

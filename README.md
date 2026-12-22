# lybpwq-ascii 

**一个文件、零依赖、在终端里放视频的 ASCII 播放器。**

单文件 Python 脚本，靠 `ffmpeg` 解码、把每一帧画成字符/色块吐给终端。
Termux（Android）、Linux、macOS 都能跑，不需要装 numpy、OpenCV 或任何 pip 包。

```
   .:-=+*#%@%%@@
  .:=*#%@@@@@@@@%#*=
```

---

## 特性

| | |
|---|---|
| **零依赖** | 只要系统里有 `ffmpeg` / `ffprobe`，代码一个 `pip install` 都不用 |
| **四种画法** | 代码彩色 / 代码黑白 / 半块色块彩色 / 半块色块黑白 |
| **真彩色** | 默认 256 色，`--truecolor` 开 24 位真彩，同色自动合并 |
| **行级差分** | 相邻两帧没变的行不重发，静止画面几乎不产生输出 |
| **流畅度旋钮** | `--flow=1~100`，1 原画质，越高越省（彩色合并颜色、黑白降灰度档位） |
| **比例旋钮** | `--height=1~100` 调字符宽高比，或 `--aspect=` 直接给数值 |
| **速度旋钮** | `--speed=1~100`，50 是原速 |
| **自装** | `python3 lybpwq.py --install` 自己复制自己并生成命令 |
| **测速** | `--bench=N` 分别报解码/渲染/写屏耗时，`--scan` 扫各尺寸能跑多少帧 |
| **终端安全** | 不擅自改终端模式，退出时清输入缓冲并复位，不会弄坏方向键 |

---

## 安装

### Termux（Android）

```bash
pkg install python ffmpeg mpv -y
curl -fsSL https://raw.githubusercontent.com/lybpwq/lybpwq-ascii/main/lybpwq.py -o ~/lybpwq.py
python3 ~/lybpwq.py --install
```

装完得到三个命令：`ascii`、`ascii-hd`、`ascii-live`。

### Linux / macOS

```bash
# 系统里有 ffmpeg 就行
curl -fsSL https://raw.githubusercontent.com/lybpwq/lybpwq-ascii/main/lybpwq.py -o ~/lybpwq.py
python3 ~/lybpwq.py --install
```

会装到 `~/.local/share/lybpwq/` 并把 `ascii` 等命令放进 `~/.local/bin/`
（确保 `~/.local/bin` 在 `PATH` 里）。

### 离线安装

下载 `lybpwq.py` 到任意位置，然后：

```bash
python3 lybpwq.py --install
```

---

## 用法

```bash
ascii "视频.mp4"                     # 最简：彩色、铺满宽度、30 帧
ascii "视频.mp4" 20                  # 指定帧率
ascii "视频.mp4" 30 --no-color       # 代码黑白
ascii-hd "视频.mp4" 20               # 半块色块（一格两像素，更细）
ascii-hd "视频.mp4" 20 --no-color    # 半块色块黑白
ascii(代码)ascii-hd(色块) "/sdcard/DCIM/Camera/video_20261127_180319.mp4（视频路径）" 20（帧率） 160（宽度） --speed=50(速度） --height=50（高度） --no-color（黑白） --no-audio（无声音) --keep(视频保持最后一帧) --flow=1（调高加帧率降画质)
```

### 三个旋钮

```bash
--speed=50      # 1 = 0.08 倍（很慢），50 = 原速，100 = 12 倍
--height=50     # 1 = 极高，50 = 原比例，100 = 极扁
--flow=1        # 1 = 原画质（默认，尺寸颜色都不动）
                # 1~79  ：只合并颜色，尺寸不变
                # 80~100：按比例缩小画面换帧率（--no-fit 可关）
```

### 其它

```
--truecolor          24 位真彩（更准，但更慢）
--max-cols=140       限制最大列数
--keep               播完保留最后一帧
--no-audio           不放声音
--once=10            只画 10 帧，用来检查效果
--bench=20           测速：解码 / 渲染 / 写屏各占多少毫秒
--scan               扫描多个尺寸，报每个尺寸能跑多少帧
--no-opt             关掉行级差分，每帧全量重绘（对比用）
```

---

## 性能提示（重要）

终端渲染的成本几乎只取决于**格子数**（列 × 行）：

| 尺寸 | 格子数 | 单帧写屏 |
|---|---|---|
| 190 × 50 | 9,500 | ≈ 30 ms |
| 472 × 177 | 83,500 | ≈ 2600 ms |

所以：

- **格子越多越慢**，和视频分辨率无关（视频再大，最终也只缩成这点格子）
- 想更流畅，最有效的办法是**把终端字体调大**或**把终端「最小宽度」调回默认**——
  画面照样铺满屏幕，但格子少了、帧率真的上去
- 彩色比黑白慢得多，因为几乎每一格都要发一条颜色指令；`--flow` 合并颜色能救一部分

先用 `--bench=20` 看「写屏」那一行，就知道瓶颈在哪。

---

## 环境要求

- Python 3.7+
- `ffmpeg` / `ffprobe`（解码）
- `mpv` 或 `ffplay`（可选，出声）
- 一个支持 ANSI 的终端（Termux、iTerm2、Windows Terminal、GNOME Terminal 等）

---

## 许可

MIT，见 [LICENSE](LICENSE)。

---

## English

**lybpwq-ascii** is a single-file, dependency-free ASCII/ANSI video player for
the terminal. It pipes raw frames from `ffmpeg`, maps luminance to characters
(or half-block `▀` cells for 2× vertical detail), and writes ANSI 256-color /
truecolor output with per-line diffing.

```bash
pkg install ffmpeg python mpv   # Termux
curl -fsSL https://raw.githubusercontent.com/lybpwq/lybpwq-ascii/main/lybpwq.py -o lybpwq.py
python3 lybpwq.py --install
ascii video.mp4 30
```

No numpy, no OpenCV, no pip packages. Works on Termux, Linux and macOS.
Frame rate is limited by how many character cells your terminal can repaint —
fewer, bigger cells = smoother playback.

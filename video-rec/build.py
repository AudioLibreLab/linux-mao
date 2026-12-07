#!/usr/bin/env python3
"""Post-process a demo-rec session directory.

    build.py SESSION_DIR

1. Transcribe voix.flac with Whisper (whisper-ctranslate2) -> transcript/voix.{srt,txt,json}
2. Find the JamCapture takes recorded during the session (mixed .flac, named
   <song>_YYYYMMDD_HHMMSS.flac) and compute their offset in the video.
3. Rewrite the "Transcription" and "Prises JamCapture" sections of journal.md.
4. Assemble demo.mp4: screen (1080p) + voice + takes at their offset,
   with the transcript as a subtitle track, plus demo.<lang>.vtt for the web.

Each step is skipped when its output already exists (delete it to redo it).
Env: DEMO_WHISPER_MODEL (default small), DEMO_LANG (default fr),
DEMO_TAKES (JamCapture recordings directory, default read from
~/.config/jamcapture.yaml, else ~/Audio/JamCapture/Recordings).
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Words Whisper gets wrong without help.
VOCAB = ("JamCapture, JJazzLab, PipeWire, Focusrite Scarlett, FluidSynth, basse, "
         "backing track, monitoring, Hydrogen, Carla, AudioLibreLab, logiciel libre.")

d = Path(sys.argv[1]).expanduser().resolve()
voice, screen, journal = d / "voix.flac", d / "ecran.mp4", d / "journal.md"
tdir = d / "transcript"


def run(cmd):
    print("+", " ".join(str(c) for c in cmd[:6]), "...", flush=True)
    subprocess.run(cmd, check=True)


def duration(f):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(f)], capture_output=True, text=True, check=True)
    return float(out.stdout)


def mmss(s):
    return f"{int(s) // 60:02d}:{int(s) % 60:02d}"


# Session start: date from the directory name, time from the journal's first step.
m = re.search(r"(\d{4}-\d{2}-\d{2})-\d{4}$", d.name)
t = re.search(r"^- (\d{2}:\d{2}:\d{2}) — Début", journal.read_text(), re.M)
if not (m and t):
    sys.exit(f"cannot find the session start time in {journal}")
# Warn when the voice clipped (gain too high: DEMO_MIC_GAIN).
st = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(voice), "-af",
                     "astats=measure_overall=Peak_count+Number_of_samples+Peak_level:measure_perchannel=none",
                     "-f", "null", "-"], capture_output=True, text=True).stderr
peaks = float(re.search(r"Peak count: ([\d.]+)", st)[1])
samples = float(re.search(r"Number of samples: ([\d.]+)", st)[1])
peak_db = float(re.search(r"Peak level dB: (-?[\d.]+|-inf)", st)[1])
if peak_db > -0.5 and peaks / samples > 0.0005:
    print(f"\n*** ATTENTION : voix saturée ({100 * peaks / samples:.1f} % des échantillons écrêtés)."
          " Baisse DEMO_MIC_GAIN (actuel : défaut 30) ou éloigne le micro. ***\n", flush=True)
start = datetime.fromisoformat(f"{m[1]} {t[1]}")
length = duration(voice)

# 1. Transcription
if not (tdir / "voix.json").exists():
    whisper = shutil.which("whisper-ctranslate2")
    if not whisper:
        sys.exit("whisper-ctranslate2 missing: uv tool install --python 3.12 whisper-ctranslate2")
    run([whisper, "--model", os.environ.get("DEMO_WHISPER_MODEL", "small"),
         "--language", os.environ.get("DEMO_LANG", "fr"), "--device", "cpu",
         "--compute_type", "int8", "--threads", str(os.cpu_count() or 4),
         "--vad_filter", "True", "--initial_prompt", VOCAB,
         "--output_format", "all", "--output_dir", str(tdir), str(voice)])
segments = json.loads((tdir / "voix.json").read_text())["segments"]

# 2. JamCapture takes recorded during the session
takes_dir = os.environ.get("DEMO_TAKES")
if not takes_dir:
    cfg = Path("~/.config/jamcapture.yaml").expanduser()
    found = re.findall(r"recordings_directory:\s*(\S+)", cfg.read_text()) if cfg.exists() else []
    takes_dir = next((f for f in found if f != '""'), "~/Audio/JamCapture/Recordings")
takes = []
for f in sorted(Path(takes_dir).expanduser().glob("*.flac")):
    ts = re.search(r"_(\d{8}_\d{6})\.flac$", f.name)
    if not ts:
        continue
    offset = (datetime.strptime(ts[1], "%Y%m%d_%H%M%S") - start).total_seconds()
    if 0 <= offset < length:
        takes.append((f, offset, duration(f)))

# 3. Journal: replace the generated sections
text = re.split(r"\n## (?:Transcription|Prises JamCapture)\b", journal.read_text())[0].rstrip()
lines = ["", "", "## Prises JamCapture", ""]
lines += [f"- {mmss(o)} ({(start + timedelta(seconds=o)):%H:%M:%S}) — `{f}` ({mmss(n)})"
          for f, o, n in takes] or ["- aucune prise pendant la session"]
lines += ["", "## Transcription", "", "Temps dans la vidéo, puis heure.", ""]
lines += [f"- {mmss(s['start'])} ({(start + timedelta(seconds=s['start'])):%H:%M:%S}) {s['text'].strip()}"
          for s in segments]
journal.write_text(text + "\n".join(lines) + "\n")

# 4. Video
demo = d / "demo.mp4"
if not demo.exists():
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y",
           "-i", str(screen), "-i", str(voice)]
    for f, _, _ in takes:
        cmd += ["-i", str(f)]
    cmd += ["-i", str(tdir / "voix.srt")]
    fg = ["[0:v]fps=30,scale=-2:1080,format=yuv420p[v]",
          "[1:a]adeclip,highpass=f=80,dynaudnorm=f=150:g=15,aformat=channel_layouts=stereo[a1]"]
    mix = "[a1]"
    for i, (_, o, _) in enumerate(takes, start=2):
        fg.append(f"[{i}:a]adelay={int(o * 1000)}:all=1,aformat=channel_layouts=stereo[a{i}]")
        mix += f"[a{i}]"
    fg.append(f"{mix}amix=inputs={len(takes) + 1}:duration=first:normalize=0,alimiter=limit=0.9[a]")
    sub = len(takes) + 2
    cmd += ["-filter_complex", ";".join(fg), "-map", "[v]", "-map", "[a]", "-map", f"{sub}:s",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text",
            "-metadata:s:s:0", f"language={os.environ.get('DEMO_LANG', 'fr')}",
            "-movflags", "+faststart", str(demo)]
    run(cmd)

# Subtitles for a web page (<track src="demo.fr.vtt">)
vtt = d / f"demo.{os.environ.get('DEMO_LANG', 'fr')}.vtt"
if not vtt.exists():
    run(["ffmpeg", "-v", "error", "-y", "-i", str(tdir / "voix.srt"), str(vtt)])

print(f"\n{journal}\n{demo}\n{len(takes)} prise(s) JamCapture, {len(segments)} phrases transcrites")

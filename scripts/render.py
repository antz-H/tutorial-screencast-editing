"""Render a curated screencast timeline to a 1080p MP4 with FFmpeg."""

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile


WIDTH, HEIGHT = 1920, 1080
AUDIO_RATE = 48000
PALE = "0xEDF1EA"
FOREST = "0x192C23"
ACCENT = "0x72A177"
PANEL = {
    "sidebar": (702, 102, 1150, 830),
    "focus": (68, 102, 1784, 830),
    "left": (70, 174, 706, 614),
    "right": (820, 174, 1030, 614),
}


def run(command, cwd):
    process = subprocess.run(command, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    if process.returncode:
        raise RuntimeError(process.stderr.strip() or f"{command[0]} exited with {process.returncode}")
    return process.stdout


def timecode(seconds):
    minutes, hundredths = divmod(max(0, round(seconds * 100)), 6000)
    hours, minutes = divmod(minutes, 60)
    seconds, hundredths = divmod(hundredths, 100)
    return f"{hours}:{minutes:02}:{seconds:02}.{hundredths:02}"


def clock(value):
    return f"{value:.9f}"


def clean_ass(text):
    return str(text).replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", r"\N")


def style_sheet(font):
    styles = [
        ("Caption", 40, "F7FBF9", 0, 5),
        ("Header", 29, "193320", -1, 4),
        ("Chapter", 25, "426A41", 0, 6),
        ("Label", 26, "3E7744", -1, 4),
        ("Display", 56, "21321B", -1, 4),
        ("Detail", 28, "476353", 0, 4),
        ("EndTitle", 63, "EDF7F2", -1, 4),
        ("EndStep", 36, "F2F8EF", -1, 4),
        ("EndAccent", 29, "B0D6AE", -1, 4),
        ("EndDetail", 26, "C6D6BE", 0, 4),
    ]
    header = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
    ]
    for name, size, rgb, bold, alignment in styles:
        bgr = rgb[4:6] + rgb[2:4] + rgb[0:2]
        header.append(
            f"Style: {name},{font},{size},&H00{bgr},&H00FFFFFF,&H00000000,&H00000000,"
            f"{bold},0,0,0,100,100,0,0,1,0,0,{alignment},76,76,0,1"
        )
    return header + [
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]


def box(x, y, w, h, color, thickness="fill"):
    return f"drawbox=x={x}:y={y}:w={w}:h={h}:c={color}:t={thickness}"


def highlight(rect, color, start, stop, thickness="fill"):
    return f"{box(*rect, color, thickness)}:enable='gte(t,{clock(start)})*lt(t,{clock(stop)})'"


def relative_range(row, duration):
    start = float(row.get("start", 0))
    stop = float(row.get("end", duration))
    if not 0 <= start < stop <= duration + 0.00001:
        raise ValueError(f"invalid relative range {start}–{stop} for a {duration:.3f}s shot")
    return start, min(stop, duration)


def crop_filter(crop, dimensions, region, *, top=False):
    source_w, source_h = dimensions
    x, y, w, h = crop if crop is not None else (0, 0, source_w, source_h)
    if not all(isinstance(v, int) for v in (x, y, w, h)):
        raise ValueError("crop coordinates must be pixels given as integers")
    if x < 0 or y < 0 or min(w, h) < 2 or x+w > source_w or y+h > source_h:
        raise ValueError(f"crop {(x, y, w, h)} lies outside the {source_w}×{source_h} source")
    left, upper, max_w, max_h = region
    scale = min(max_w / w, max_h / h)
    out_w, out_h = max(2, round(w*scale/2)*2), max(2, round(h*scale/2)*2)
    px = left + (max_w-out_w)//2
    py = upper if top else upper + (max_h-out_h)//2
    rect = (px//2*2, py//2*2, out_w, out_h)
    filter_ = f"crop={w}:{h}:{x}:{y}:exact=1,scale={out_w}:{out_h}:flags=lanczos,setsar=1"
    return filter_, rect


def make_scene(shot, title, font, duration, dimensions):
    layout = shot.get("layout", "sidebar")
    lines = style_sheet(font)
    filters = [box(0, 950, 1920, 130, FOREST if layout != "end" else "0x14251D")]

    def label(style, x, y, value, start=0, stop=duration):
        if value:
            lines.append(
                f"Dialogue: 0,{timecode(start)},{timecode(stop)},{style},,0,0,0,,"
                f"{{\\pos({x},{y})}}{clean_ass(value)}"
            )

    if layout == "end":
        graph = "[0:v]setsar=1[canvas]"
        label("EndAccent", 115, 158, title)
        label("EndTitle", 109, 277, shot["heading"])
        filters.append(box(114, 369, 1692, 2, "0x568164"))
        steps = shot.get("steps", [])
        if len(steps) > 3:
            raise ValueError("an end card can fit up to three steps")
        step_width = 1692 // max(1, len(steps))
        for index, step in enumerate(steps):
            x = 116 + index*step_width
            rect = (x, 459, step_width-60, 2)
            filters.append(box(*rect, "0x6E9A77"))
            if "start" in step or "end" in step:
                start, stop = relative_range(step, duration)
                filters.append(highlight((x, 458, step_width-60, 5), "0xBBE3A9", start, stop))
            label("EndStep", x+13, 534, step["heading"])
            label("EndDetail", x+14, 608, step.get("detail"))
            if index+1 < len(steps):
                label("EndAccent", x+step_width-39, 534, "→")
        if shot.get("invitation"):
            start, stop = relative_range({"start": shot.get("invitation_start", 0)}, duration)
            label("EndStep", 129, 790, shot["invitation"], start, stop)
    else:
        filters.extend([box(68, 83, 1784, 1, "0xBAC9BB"), box(68, 32, 3, 26, "0x508164")])
        label("Header", 83, 45, title)
        label("Chapter", 1848, 45, shot.get("chapter"))

        def add_panel(crop, region, top=False):
            effect, (x, y, w, h) = crop_filter(crop, dimensions, region, top=top)
            filters.append(box(x-1, y-1, w+2, h+2, "0xBCC8BE", 1))
            return effect, (x, y, w, h)

        if layout == "compare":
            left, right = shot["left"], shot["right"]
            lf, (lx, ly, _, lh) = add_panel(left.get("crop"), PANEL["left"], top=True)
            rf, (rx, ry, _, rh) = add_panel(right.get("crop"), PANEL["right"], top=True)
            graph = (
                "[0:v]split=2[left][right];"
                f"[left]{lf},pad={WIDTH}:{HEIGHT}:{lx}:{ly}:{PALE}[base];"
                f"[right]{rf}[detail];[base][detail]overlay={rx}:{ry}:shortest=1[canvas]"
            )
            for item, x, y in ((left, 70, ly+lh), (right, 820, ry+rh)):
                label("Label", x, 132, item.get("label"))
                label("Detail", x, y+55, item.get("note"))
        elif layout in {"sidebar", "focus"}:
            effect, (x, y, w, h) = add_panel(shot.get("crop"), PANEL[layout])
            graph = f"[0:v]{effect},pad={WIDTH}:{HEIGHT}:{x}:{y}:{PALE}[canvas]"
            if layout == "sidebar":
                heading = shot["heading"]
                heading = heading.splitlines() if isinstance(heading, str) else heading
                if not 1 <= len(heading) <= 2:
                    raise ValueError("sidebar heading must have one or two lines")
                label("Label", 111, 269, shot.get("label"))
                for index, line in enumerate(heading):
                    label("Display", 107, 353+77*index, line)
                filters.append(box(111, 505, 58, 4, ACCENT))
                label("Detail", 111, 552, shot.get("detail"))
            for mark in shot.get("highlights", []):
                start, stop = relative_range(mark, duration)
                mx, my, mw, mh = mark["box"]
                if min(mx, my) < 0 or min(mw, mh) <= 0 or max(mx+mw, my+mh) > 1.00001:
                    raise ValueError(f"highlight box outside the cropped frame: {mark['box']}")
                rect = (x+round(mx*w), y+round(my*h), round(mw*w), round(mh*h))
                filters.append(highlight(rect, "0x4E946B@0.88", start, stop, 3))
        else:
            raise ValueError(f"unknown layout {layout!r}")

    caption_stop = 0.0
    for cue in shot.get("captions", []):
        start, stop = relative_range(cue, duration)
        if start < caption_stop - 0.00001:
            raise ValueError("subtitles in the same shot must be ordered and must not overlap")
        label("Caption", 960, 1005, cue["text"], start, stop)
        caption_stop = stop
    return graph + ";[canvas]" + ",".join(filters + ["ass=scene.ass", "format=yuv420p"]) + "[video]", lines


def media_info(path, work):
    data = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], work))
    video = next((s for s in data["streams"] if s["codec_type"] == "video" and not s["disposition"].get("attached_pic")), None)
    dimensions = None
    if video:
        dimensions = (video["width"], video["height"])
        rotation = next((m["rotation"] for m in video.get("side_data_list", []) if "rotation" in m), 0)
        if abs(rotation) % 180 == 90:
            dimensions = dimensions[::-1]
    audio = any(s["codec_type"] == "audio" for s in data["streams"])
    return dimensions, audio


def resolve_source(configured, relative_to):
    if not configured:
        raise ValueError("the timeline or shot needs a source file")
    path = (relative_to / configured).resolve()
    if not path.is_file():
        raise ValueError(f"source file does not exist: {path}")
    return path


def render(timeline, plan_dir, output, work):
    fps = int(timeline.get("fps", 30))
    if fps not in {15, 24, 25, 30, 48, 50, 60}:
        raise ValueError("fps must be one of 15, 24, 25, 30, 48, 50 or 60")
    title = timeline["title"]
    font = timeline.get("font", "Microsoft YaHei")
    if "," in font or "\n" in font or "\r" in font:
        raise ValueError("font must be a single installed font family name")
    shots = timeline["shots"]
    if not shots:
        raise ValueError("the timeline must contain a shot")
    ffmpeg = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    clips, boundaries = [], []
    previous_audio = None
    start_frame = 0
    source_cache = {}
    for shot in shots:
        ending = shot.get("layout") == "end"
        start = float(shot.get("start", 0))
        requested = float(shot["duration"]) if ending else float(shot["end"])-start
        if not math.isfinite(requested) or requested <= 0 or start < 0:
            raise ValueError("each shot needs a positive duration and a nonnegative source in-point")
        count = max(1, round(requested*fps))
        duration = count/fps
        path = None if ending else resolve_source(shot.get("source", timeline.get("source")), plan_dir)
        if path and path not in source_cache:
            source_cache[path] = media_info(path, work)
        dimensions, has_audio = source_cache.get(path, (None, False))
        if path and dimensions is None:
            raise ValueError(f"video stream not found: {path}")
        graph, lines = make_scene(shot, title, font, max(requested, duration), dimensions)
        scene = work / "scene.ass"
        scene.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        number = len(clips)
        video = f"shot-{number:04}.mp4"
        if ending:
            source = ["-f", "lavfi", "-i", f"color={FOREST}:s={WIDTH}x{HEIGHT}:r={fps}"]
        else:
            source = ["-ss", clock(start), "-t", clock(duration+1/fps), "-i", str(path)]
            timing = f"[0:v]fps={fps}:start_time=0,tpad=stop_mode=clone:stop=2[trimmed];"
            graph = timing + graph.replace("[0:v]", "[trimmed]")
        run(ffmpeg + source + [
            "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[video]", "-an",
            "-frames:v", str(count), "-c:v", "libx264", "-preset", "fast", "-crf", "16",
            "-threads", "3", "-video_track_timescale", "90000", video,
        ], work)
        frames = int(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=nb_frames", "-of", "csv=p=0", video], work).strip())
        if frames != count:
            raise ValueError(f"shot {number+1} produced {frames} of {count} frames at source time {start}")

        samples = round((start_frame+count)*AUDIO_RATE/fps)-round(start_frame*AUDIO_RATE/fps)
        narration = shot.get("narration", {}) if ending else {}
        audio_path = resolve_source(narration["source"], plan_dir) if narration else path if has_audio else None
        audio_start = float(narration.get("start", 0)) if ending else start
        audio_offset = float(narration.get("offset", 0))
        audio = f"shot-{number:04}.f32"
        if audio_path and 0 <= audio_offset < duration and audio_start >= 0:
            source = ["-ss", clock(audio_start), "-t", clock(duration-audio_offset), "-i", str(audio_path)]
            effects = [f"aresample={AUDIO_RATE}"]
            if previous_audio is None or previous_audio[0] != audio_path or abs(previous_audio[1]-audio_start) > .002:
                effects.append("afade=t=in:d=0.010")
            following = shots[number+1] if number+1 < len(shots) else None
            contiguous = (
                path is not None and following is not None and following.get("layout") != "end"
                and resolve_source(following.get("source", timeline.get("source")), plan_dir) == path
                and abs(start+duration-float(following.get("start", 0))) <= .002
            )
            if not contiguous:
                fade_at = max(0, duration-audio_offset-.012)
                effects.append(f"afade=t=out:st={clock(fade_at)}:d=0.012")
            if narration:
                effects.append(f"adelay={round(audio_offset*1000)}:all=1")
            previous_audio = (audio_path, audio_start+duration)
        elif audio_path:
            raise ValueError("audio offset or in-point lies outside the shot")
        else:
            source = ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
            effects, previous_audio = [], None
        effects += ["apad", f"atrim=end_sample={samples}"]
        run(ffmpeg + source + ["-map", "0:a:0", "-vn", "-af", ",".join(effects),
                               "-ar", str(AUDIO_RATE), "-ac", "2", "-f", "f32le", audio], work)
        clips.append((video, audio, duration))
        chapter = shot.get("chapter") or ("总结" if ending else title)
        if not boundaries or boundaries[-1][1] != chapter:
            boundaries.append((start_frame, chapter))
        start_frame += count
        print(f"Rendered {number+1}/{len(shots)} · {chapter} · {duration:.2f}s", flush=True)

    (work / "video.txt").write_text(
        "".join(f"file '{video}'\nduration {clock(duration)}\n" for video, _, duration in clips), encoding="ascii",
    )
    with (work / "audio.f32").open("wb") as track:
        for _, audio, _ in clips:
            with (work / audio).open("rb") as incoming:
                shutil.copyfileobj(incoming, track)
    metadata = [";FFMETADATA1", f"title={metadata_text(title)}"]
    for (start, chapter), (stop, _) in zip(boundaries, boundaries[1:] + [(start_frame, None)]):
        metadata.extend(["[CHAPTER]", f"TIMEBASE=1/{fps}", f"START={start}", f"END={stop}",
                         f"title={metadata_text(chapter)}"])
    (work / "chapters.txt").write_text("\n".join(metadata)+"\n", encoding="utf-8")
    normalize = "highpass=f=72,afftdn=nr=5:nf=-58,loudnorm=I=-16:TP=-1.5:LRA=7"
    samples = round(start_frame*AUDIO_RATE/fps)
    run(ffmpeg + [
        "-f", "concat", "-safe", "0", "-i", "video.txt",
        "-f", "f32le", "-ar", str(AUDIO_RATE), "-ac", "2", "-i", "audio.f32",
        "-f", "ffmetadata", "-i", "chapters.txt", "-map", "0:v:0", "-map", "1:a:0",
        "-map_metadata", "2", "-map_chapters", "2", "-c:v", "copy",
        "-af", f"{normalize},aresample={AUDIO_RATE},atrim=end_sample={samples},asetpts=N/SR/TB",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "complete.mp4",
    ], work)
    shutil.copyfile(work / "complete.mp4", output)


def metadata_text(value):
    return "".join("\\"+c if c in "\\#;=\n" else c for c in value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() != ".mp4" or output.exists():
        parser.error("output must be a new .mp4 file")
    if not all(shutil.which(binary) for binary in ("ffmpeg", "ffprobe")):
        parser.error("ffmpeg and ffprobe must be available on PATH")
    try:
        plan = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="screencast-", dir=output.parent) as temporary:
            render(plan, args.timeline.resolve().parent, output, Path(temporary))
    except (KeyError, ValueError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Render failed: {exc}\n")

#!/usr/bin/env python3
"""Record a loaded song's autoplay gameplay on an X11 desktop."""

import argparse
from array import array
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL,
                                   timeout=5).strip()


def ffmpeg_error(log_path):
    lines = log_path.read_text(errors="replace").strip().splitlines()
    return "\n".join(lines[-8:]) or "ffmpeg exited without an error message"


def window_for(pid):
    for wid in run("xdotool", "search", "--pid", str(pid)).splitlines():
        details = run("xwininfo", "-id", wid)
        def value(label):
            match = re.search(r"^\s*" + re.escape(label) + r":\s*(-?\d+)", details, re.M)
            return int(match.group(1)) if match else None
        width, height = value("Width"), value("Height")
        if width and height and width >= 320 and height >= 240:
            return wid, width, height
    return None


def song_title(song_dir):
    simfiles = sorted(song_dir.glob("*.ssc")) or sorted(song_dir.glob("*.sm"))
    if not simfiles:
        return None
    contents = simfiles[0].read_text(encoding="utf-8-sig", errors="replace")
    match = re.search(r"(?im)^\s*#TITLE\s*:\s*([^;]*);", contents)
    return " ".join(match.group(1).split()) if match else song_dir.name


def safe_filename(title):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:160]
    return name or "Untitled"


def resolve_game_asset(game, path):
    asset = Path(path)
    if asset.is_file():
        return asset
    asset = game.resolve().parent / path.lstrip("/")
    if not asset.is_file():
        raise RuntimeError(f"game audio file not found: {path}")
    return asset


def write_assist_ticks(game, events_file, frame_zero_file, output_file):
    lines = events_file.read_text().splitlines()
    if len(lines) < 2:
        return False
    sample_path = resolve_game_asset(game, lines[0])
    sample_bytes = subprocess.check_output([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(sample_path),
        "-f", "s16le", "-ar", "48000", "-ac", "2", "pipe:1"])
    sample = array("h")
    sample.frombytes(sample_bytes)
    if sys.byteorder != "little":
        sample.byteswap()
    frame_zero = int(frame_zero_file.read_text().strip())
    starts = [round((int(value) - frame_zero) * 48000 / 1000000) * 2
              for value in lines[1:]]
    starts = [start for start in starts if start + len(sample) > 0]
    if not starts:
        return False
    last_sample = max((start + len(sample) for start in starts), default=0)
    mixed = array("h", [0]) * max(0, last_sample)
    for start in starts:
        for index, value in enumerate(sample):
            target = start + index
            if 0 <= target < len(mixed):
                mixed[target] = max(-32768, min(32767, mixed[target] + value))
    if sys.byteorder != "little":
        mixed.byteswap()
    output_file.write_bytes(mixed.tobytes())
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("song", nargs="?", help="loaded song as Group/Song")
    parser.add_argument("output", nargs="?", type=Path, help="output MP4")
    parser.add_argument("--pack", help="record every song in Songs/PACK")
    parser.add_argument("--output-dir", type=Path,
                        help="directory for pack MP4s (default: PACK)")
    parser.add_argument("--p1", "--left", "--difficulty", dest="p1_chart",
                        help="player 1 difficulty or edit description; defaults to hardest")
    parser.add_argument("--p2", "--right", dest="p2_chart",
                        help="player 2 difficulty or edit description; defaults to hardest")
    parser.add_argument("--p1-reverse", action="store_true",
                        help="enable Reverse for player 1")
    parser.add_argument("--p2-reverse", action="store_true",
                        help="enable Reverse for player 2")
    parser.add_argument("--p1-mod", action="append", default=[], metavar="MOD",
                        help="player 1 mod, repeatable (e.g. '50%% Mini')")
    parser.add_argument("--p2-mod", action="append", default=[], metavar="MOD",
                        help="player 2 mod, repeatable (e.g. 'Mini')")
    parser.add_argument("--assist-tick", action="store_true",
                        help="mix the chart's assist clap into the video")
    parser.add_argument("--style", default="single")
    parser.add_argument("--speed", "--speed-mod", dest="speed_mod",
                        help="speed mod such as M400 or C400")
    parser.add_argument("--game", type=Path, default=Path(__file__).resolve().parents[1] / "itgmania")
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--crf", type=int, default=18,
                        help="H.264 quality (0-51; lower is better, default: 18)")
    parser.add_argument("--preset", default="veryfast",
                        choices=("ultrafast", "superfast", "veryfast", "faster",
                                 "fast", "medium", "slow", "slower", "veryslow"),
                        help="H.264 encoding speed/efficiency (default: veryfast)")
    parser.add_argument("--realtime", action="store_true",
                        help="use the existing live desktop capture")
    args = parser.parse_args()
    if not os.environ.get("DISPLAY"):
        parser.error("X11 DISPLAY is required")
    if args.fps < 1 or args.fps > 120:
        parser.error("--fps must be between 1 and 120")
    if args.crf < 0 or args.crf > 51:
        parser.error("--crf must be between 0 and 51")
    commands = ("ffmpeg", "xdotool", "xwininfo")
    if args.realtime:
        commands += ("pactl",)
    for command in commands:
        if not shutil.which(command):
            parser.error(f"missing dependency: {command}")
    if not args.game.is_file():
        parser.error(f"game executable not found: {args.game} (pass --game)")
    if args.pack:
        if args.song or args.output:
            parser.error("use --pack with --output-dir, without song or output arguments")
        if args.pack in (".", "..") or "/" in args.pack or "\\" in args.pack or ";" in args.pack:
            parser.error("--pack must be a single pack directory name")
    else:
        if not args.song or not args.output:
            parser.error("provide song and output, or use --pack")
        if args.output_dir:
            parser.error("--output-dir requires --pack")
        if args.output.exists():
            parser.error(f"output already exists: {args.output}")
        if args.song.count("/") != 1 or ";" in args.song:
            parser.error("song must be Group/Song and cannot contain semicolons")
    if args.style != "single" and (args.p2_chart or args.p2_reverse or args.p2_mod):
        parser.error("player 2 options are only available for --style single")
    if any(";" in mod or "\n" in mod for mod in args.p1_mod + args.p2_mod):
        parser.error("player mods cannot contain semicolons or newlines")
    if args.speed_mod and not re.fullmatch(r"[MCmc][1-9][0-9]*(?:\.[0-9]+)?", args.speed_mod):
        parser.error("--speed must be a positive M or C speed, such as M400 or C400")

    if args.pack:
        songs_root = args.game.resolve().parent / "Songs"
        pack_dir = songs_root / args.pack
        if not pack_dir.is_dir():
            matches = [path for path in songs_root.iterdir() if path.is_dir()
                       and path.name.casefold() == args.pack.casefold()] if songs_root.is_dir() else []
            if not matches:
                parser.error(f"song pack not found: {args.pack}")
            pack_dir = sorted(matches)[0]
        output_dir = args.output_dir or Path(pack_dir.name)
        jobs = []
        used_names = set()
        for song_dir in sorted(pack_dir.iterdir(), key=lambda path: path.name.casefold()):
            if not song_dir.is_dir():
                continue
            title = song_title(song_dir)
            if title is None:
                continue
            base = safe_filename(title)
            name = base
            suffix = 2
            while name.casefold() in used_names:
                name = f"{base} ({suffix})"
                suffix += 1
            used_names.add(name.casefold())
            jobs.append((f"{pack_dir.name}/{song_dir.name}", output_dir / f"{name}.mp4"))
        if not jobs:
            parser.error(f"no .ssc or .sm songs found in {pack_dir}")
        print(f"Found {len(jobs)} songs in {pack_dir.name}", flush=True)
        failed = []
        for index, (song, output) in enumerate(jobs, 1):
            print(f"[{index}/{len(jobs)}] {song}", flush=True)
            if output.exists():
                print(f"Skipping existing {output}", flush=True)
                continue
            args.song, args.output = song, output
            try:
                record_song(args)
            except (RuntimeError, subprocess.CalledProcessError,
                    subprocess.TimeoutExpired, OSError) as exc:
                failed.append(song)
                print(f"Failed {song}: {exc}", file=sys.stderr, flush=True)
        if failed:
            raise RuntimeError(f"{len(failed)} of {len(jobs)} pack recordings failed")
        print(f"Pack complete: {len(jobs)} songs", flush=True)
        return

    record_song(args)


def record_song(args):
    with tempfile.TemporaryDirectory(prefix="itg-capture-") as temporary:
        ready = Path(temporary) / "ready"
        done = Path(temporary) / "done"
        error = Path(temporary) / "error"
        ffmpeg_log = Path(temporary) / "ffmpeg.log"
        frames = Path(temporary) / "frames.rgba"
        metadata = Path(temporary) / "music.txt"
        tick_events = Path(temporary) / "ticks.txt"
        frame_zero = Path(temporary) / "frame_zero.txt"
        tick_audio = Path(temporary) / "ticks.pcm"
        video = Path(temporary) / "video.mp4"
        if not args.realtime:
            os.mkfifo(frames)
        style = "versus" if args.style == "single" else args.style
        mode = f"playmode,regular;style,{style};song,{args.song}"
        if args.speed_mod:
            mode += f";mod,{args.speed_mod.upper()}"
        if args.assist_tick:
            mode += ";mod,clap"
        game_command = [str(args.game.resolve()), "--player=1", f"--mode={mode}",
                        f"--capture-ready={ready}", f"--capture-done={done}",
                        f"--capture-error={error}"]
        if args.style == "single":
            game_command.append("--player=2")
        if args.p1_chart:
            game_command.append(f"--capture-p1={args.p1_chart}")
        if args.p2_chart:
            game_command.append(f"--capture-p2={args.p2_chart}")
        for player in (1, 2):
            mods = list(getattr(args, f"p{player}_mod"))
            if getattr(args, f"p{player}_reverse"):
                mods.append("Reverse")
            if mods:
                game_command.append(f"--capture-mod-p{player}={','.join(mods)}")
        if not args.realtime:
            game_command += [f"--capture-frames={frames}", f"--capture-fps={args.fps}",
                             f"--capture-metadata={metadata}"]
            if args.assist_tick:
                game_command += [f"--capture-ticks={tick_events}",
                                 f"--capture-frame-zero={frame_zero}"]
        game = subprocess.Popen(game_command, cwd=args.game.resolve().parent)
        encoder = None
        try:
            deadline = time.monotonic() + 15
            window = None
            while time.monotonic() < deadline and game.poll() is None:
                try:
                    window = window_for(game.pid)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    pass
                if window:
                    break
                time.sleep(0.1)
            if not window:
                if error.exists():
                    raise RuntimeError(f"{error.read_text().strip()}: {args.song}")
                raise RuntimeError("game window did not appear")
            if error.exists():
                raise RuntimeError(f"{error.read_text().strip()}: {args.song}")
            wid, width, height = window
            # YUV420 requires even dimensions.
            width -= width % 2
            height -= height % 2
            args.output.parent.mkdir(parents=True, exist_ok=True)
            if args.realtime:
                sink = run("pactl", "get-default-sink")
                source = sink + ".monitor"
                ffmpeg_command = [
                    "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
                    "-f", "x11grab", "-framerate", str(args.fps),
                    "-window_id", str(int(wid)), "-video_size", f"{width}x{height}",
                    "-i", os.environ["DISPLAY"], "-f", "pulse", "-i", source,
                    "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", str(args.output.resolve())]
            else:
                ffmpeg_command = [
                    "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
                    "-f", "rawvideo", "-pixel_format", "rgba", "-video_size",
                    f"{width}x{height}", "-framerate", str(args.fps), "-i", str(frames),
                    "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                    "-pix_fmt", "yuv420p", str(video)]
            with ffmpeg_log.open("w") as log_file:
                encoder = subprocess.Popen(ffmpeg_command,
                                           stdin=subprocess.PIPE if args.realtime else None,
                                           stderr=log_file)
            time.sleep(0.5)
            if encoder.poll() is not None:
                raise RuntimeError(f"ffmpeg could not start capture:\n{ffmpeg_error(ffmpeg_log)}")
            ready.touch()
            charts = f"P1 {args.p1_chart or 'hardest'}"
            if args.style == "single":
                charts += f", P2 {args.p2_chart or 'hardest'}"
            print(f"Recording {args.song} ({charts}) to {args.output}", flush=True)
            while not done.exists():
                if game.poll() is not None:
                    if error.exists():
                        raise RuntimeError(f"{error.read_text().strip()}: {args.song}")
                    raise RuntimeError(f"game exited before song finished (status {game.returncode})")
                if encoder.poll() is not None:
                    raise RuntimeError(f"ffmpeg exited during capture:\n{ffmpeg_error(ffmpeg_log)}")
                time.sleep(0.2)
            if args.realtime:
                encoder.communicate(input=b"q", timeout=30)
            else:
                game.wait(timeout=30)
                encoder.wait(timeout=60)
            if encoder.returncode:
                raise RuntimeError(f"ffmpeg exited with status {encoder.returncode}:\n"
                                   f"{ffmpeg_error(ffmpeg_log)}")
            if not args.realtime:
                if not metadata.exists():
                    raise RuntimeError("game did not provide song audio metadata")
                music_path, delay_text = metadata.read_text().splitlines()[:2]
                music = resolve_game_asset(args.game, music_path)
                delay_ms = max(0, round(float(delay_text) * 1000))
                print("Adding song audio...", flush=True)
                mux_command = [
                    "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
                    "-i", str(video), "-i", str(music)]
                have_ticks = (args.assist_tick and tick_events.exists() and
                              frame_zero.exists() and
                              write_assist_ticks(args.game, tick_events,
                                                 frame_zero, tick_audio))
                if have_ticks:
                    mux_command += [
                        "-f", "s16le", "-ar", "48000", "-ac", "2", "-i",
                        str(tick_audio), "-filter_complex",
                        f"[1:a]adelay={delay_ms}:all=1,apad[main];"
                        "[2:a]volume=0.5[ticks];"
                        "[main][ticks]amix=inputs=2:duration=first:normalize=0[audio]",
                        "-map", "0:v:0", "-map", "[audio]"]
                else:
                    mux_command += ["-map", "0:v:0", "-map", "1:a:0",
                                    "-filter:a", f"adelay={delay_ms}:all=1,apad"]
                mux_command += [
                    "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                    str(args.output.resolve())]
                subprocess.run(mux_command, check=True)
            print(f"Saved {args.output}")
        except Exception as exc:
            error.write_text(str(exc))
            raise
        finally:
            if encoder and encoder.poll() is None:
                encoder.terminate()
                encoder.wait()
            if game.poll() is None:
                game.terminate()
                game.wait()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))

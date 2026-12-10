# Record a chart as MP4

On an X11 desktop, build ITGmania, install `ffmpeg`, `xdotool`, and `xwininfo`,
then run:

```sh
python3 Tools/chart_to_mp4.py 'Pack Name/Song Name' friend.mp4 \
  --p1 Hard --p2 Challenge --speed M400
```

To record a whole pack, use its directory name under `Songs`:

```sh
python3 Tools/chart_to_mp4.py --pack 'StepMania 5' --output-dir videos
```

This writes `videos/<song title>.mp4` for each song with a `.ssc` or `.sm`
simfile. Omit `--output-dir` to create a directory named after the pack in the
current directory. Existing MP4s are skipped, so rerunning the command resumes
the pack. Songs with the same title receive `(2)`, `(3)`, and so on. The same
`--p1`, `--p2`, player mods, `--assist-tick`, `--style`, `--speed`, `--fps`, `--crf`, `--preset`, and `--realtime` options apply to
the whole pack. A failed song is reported and the remaining songs continue.

The song must already be in the game's Songs directory. The command starts the
game with autoplay. For single charts it joins both players in versus mode;
`--p1` and `--p2` select the difficulty or edit description for each side.
Each omitted side uses the chart with the highest meter. `--difficulty` remains
an alias for `--p1`. For doubles, `--style double` keeps one player and accepts
only `--p1`.

Use `--p1-reverse` or `--p2-reverse` to reverse one side. Add other player
options with repeatable `--p1-mod` and `--p2-mod` arguments, for example:

```sh
python3 Tools/chart_to_mp4.py 'Pack Name/Song Name' friend.mp4 \
  --p1-reverse --p1-mod '50% Mini' --p2-mod Mini --assist-tick
```

`--assist-tick` enables the game's assist clap. In fast export, its clap sample
is mixed into the MP4 audio directly. The clap follows player 1's chart.

By default it advances gameplay one frame at a time at the requested `--fps`
(60 by default), sends the frames
directly to FFmpeg, then adds the song's music file to the MP4. Rendering can
finish faster than the resulting video's duration; speed depends on graphics
and encoding performance. This mode needs a song music file. It does not mix
game sound effects or keysounds into the output, except the assist clap when
`--assist-tick` is set. The game uses a silent sound
driver during fast export, so its audio is not played through desktop speakers
or captured from a microphone. Movie backgrounds wait for
decoded frames during fast export, so songs with video can render more slowly.
The game's FPS display shows the requested video frame rate, since export uses
a virtual clock. The log's `Frame export` line reports actual wall-clock speed.
During fast export the game window may appear frozen because frames are read
directly from the back buffer without presenting them to the desktop.
The terminal reports rendered frames, video time, and wall-clock speed every
two seconds, followed by the audio mux step.

Use `--realtime` to record the live gameplay window and desktop audio instead.
That mode also requires `pactl`, uses the default PulseAudio sink's monitor,
and records other system
sounds routed to the sink.

The default executable is `itgmania` at the repository root. Use `--game PATH`
for another build. If FFmpeg cannot start, its error output is printed.

`--style` defaults to `single`; for doubles charts use `--style double`.
`--speed` accepts positive `M` or `C` values such as `M400` or `C400`.
Omit it to use the game's current speed setting. The AutoPlay status text is
hidden in recordings.
Video defaults to H.264 CRF 18 with the `veryfast` preset, improving quality
over the previous CRF 23 `ultrafast` setting. Lower `--crf` values increase
quality and file size; slower `--preset` values improve compression but take
longer to encode. Use `--preset ultrafast --crf 23` for the previous behavior.
Wayland sessions need X11/XWayland capture support and an X11 `DISPLAY`.

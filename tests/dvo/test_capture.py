"""Microphone capture: tool preference, argv shape, and failing soft."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from digivoice.capture import (
    BITS,
    CHANNELS,
    DEFAULT_HOLD_SECONDS,
    DEFAULT_TOGGLE_SECONDS,
    SAMPLE_RATE,
    capture_argv,
    mode_seconds,
    record,
    recording_path,
    select_tool,
)
from digivoice.errors import CaptureError
from digivoice.models import VoicePaths
from digivoice.paths import resolve_paths

from tests.dvo.fakes import FakeProbe, FakeReply, FakeRunner, writes_wav

pytestmark = pytest.mark.unit


@pytest.fixture
def paths(tmp_path: Path) -> VoicePaths:
    return resolve_paths("linux", tmp_path, {"DIGIVOICE_DATA_DIR": str(tmp_path)})


def test_mode_seconds_cap_each_mode() -> None:
    assert mode_seconds("hold") == DEFAULT_HOLD_SECONDS
    assert mode_seconds("toggle") == DEFAULT_TOGGLE_SECONDS
    assert mode_seconds("default") > DEFAULT_HOLD_SECONDS


def test_sox_preferred_over_ffmpeg() -> None:
    probe = FakeProbe(commands={"sox": "/usr/bin/sox", "ffmpeg": "/usr/bin/ffmpeg"})
    assert select_tool(probe) == ("sox", "/usr/bin/sox")


def test_ffmpeg_covers_for_sox() -> None:
    assert select_tool(FakeProbe(commands={"ffmpeg": "/usr/bin/ffmpeg"})) == (
        "ffmpeg",
        "/usr/bin/ffmpeg",
    )


def test_no_capture_tool_when_neither_is_on_path() -> None:
    assert select_tool(FakeProbe(commands={"whisper-cli": "/usr/bin/whisper-cli"})) is None


def test_sox_argv_is_16k_mono_and_self_bounding() -> None:
    argv = capture_argv("sox", "/usr/bin/sox", Path("/tmp/a.wav"), 15, "darwin")
    assert argv[0] == "/usr/bin/sox"
    assert str(SAMPLE_RATE) in argv
    assert str(CHANNELS) in argv
    assert str(BITS) in argv
    assert "/tmp/a.wav" in argv
    # Old argv was `… /tmp/a.wav rec trim 0 15`. `rec` is not a sox effect:
    # SoX parses it as the output filename and the wav path as a second input,
    # so the bounded take never lands on the path `record` checks. `trim 0 N`
    # is the effect that closes the file, and it has to follow the wav.
    assert "rec" not in argv
    assert argv[argv.index("/tmp/a.wav") + 1 :] == ["trim", "0", "15"]


def test_ffmpeg_argv_bounds_the_clip_and_targets_the_mac_mic() -> None:
    argv = capture_argv("ffmpeg", "/usr/bin/ffmpeg", Path("/tmp/b.wav"), 30, "darwin")
    assert argv[0] == "/usr/bin/ffmpeg"
    assert "avfoundation" in argv
    assert argv[argv.index("-t") + 1] == "30"
    assert argv[-1] == "/tmp/b.wav"


def test_ffmpeg_on_linux_uses_alsa() -> None:
    argv = capture_argv("ffmpeg", "/usr/bin/ffmpeg", Path("/tmp/b.wav"), 30, "linux")
    assert "alsa" in argv


def test_unknown_capture_tool_is_rejected() -> None:
    with pytest.raises(CaptureError):
        capture_argv("rec", "/usr/bin/rec", Path("/tmp/c.wav"), 5, "darwin")


def test_recording_path_is_timestamped_under_the_data_dir(paths: VoicePaths) -> None:
    wav = recording_path(paths, datetime(2026, 9, 30, 12, 0, tzinfo=UTC))
    assert wav.parent == Path(paths.recordings_dir)
    assert wav.parent == Path(paths.data_dir) / "recordings"
    assert wav.name.startswith("dict-20260930T120000Z-")
    assert wav.suffix == ".wav"


def test_record_writes_a_wav_and_returns_the_path(paths: VoicePaths) -> None:
    runner = FakeRunner({"sox": writes_wav()})
    result = record(paths, FakeProbe(commands={"sox": "/usr/bin/sox"}), runner, mode="hold")
    assert result.tool == "sox"
    assert result.seconds == DEFAULT_HOLD_SECONDS
    assert Path(result.wav_path).is_file()
    assert runner.call_for("sox") is not None
    assert result.argv[0] == "/usr/bin/sox"


def test_record_honors_an_explicit_second_cap(paths: VoicePaths) -> None:
    result = record(
        paths,
        FakeProbe(commands={"sox": "/usr/bin/sox"}),
        FakeRunner({"sox": writes_wav()}),
        seconds=3,
    )
    assert result.seconds == 3
    assert result.argv[-1] == "3"


def test_record_falls_back_to_ffmpeg(paths: VoicePaths) -> None:
    result = record(
        paths,
        FakeProbe(commands={"ffmpeg": "/usr/bin/ffmpeg"}),
        FakeRunner({"ffmpeg": writes_wav()}),
    )
    assert result.tool == "ffmpeg"


def test_record_without_a_capture_tool_fails_soft(paths: VoicePaths) -> None:
    with pytest.raises(CaptureError) as excinfo:
        record(paths, FakeProbe(), FakeRunner(), platform="linux")
    assert "sox or ffmpeg" in str(excinfo.value)


def test_record_reports_the_recorder_stderr(paths: VoicePaths) -> None:
    runner = FakeRunner({"sox": FakeReply(code=1, stderr="sox FAIL formats: can't open input")})
    with pytest.raises(CaptureError) as excinfo:
        record(paths, FakeProbe(commands={"sox": "/usr/bin/sox"}), runner, platform="linux")
    assert "can't open input" in str(excinfo.value)


def test_record_rejects_a_recorder_that_wrote_nothing(paths: VoicePaths) -> None:
    runner = FakeRunner({"sox": FakeReply()})
    with pytest.raises(CaptureError) as excinfo:
        record(paths, FakeProbe(commands={"sox": "/usr/bin/sox"}), runner, platform="linux")
    assert "wrote no audio" in str(excinfo.value)


def test_record_bounds_the_recorder_with_a_timeout(paths: VoicePaths) -> None:
    runner = FakeRunner({"sox": writes_wav()})
    record(paths, FakeProbe(commands={"sox": "/usr/bin/sox"}), runner, seconds=15)
    assert runner.calls[0].timeout is not None


def test_unbounded_sox_argv_omits_trim_but_pauses_on_silence() -> None:
    argv = capture_argv("sox", "/usr/bin/sox", Path("/tmp/a.wav"), 1800, "darwin", unbounded=True)
    assert "trim" not in argv
    assert "rec" not in argv
    assert "silence" in argv
    assert argv[argv.index("silence") + 5] == "10.0"


def test_unbounded_sox_argv_silence_pause_is_configurable() -> None:
    argv = capture_argv(
        "sox", "/usr/bin/sox", Path("/tmp/a.wav"), 1800, "darwin", unbounded=True, silence_pause=5
    )
    assert argv[argv.index("silence") + 5] == "5"


def test_toggle_safety_cap_is_not_a_ux_limit() -> None:
    from digivoice.capture import SILENCE_PAUSE_SECONDS

    assert DEFAULT_TOGGLE_SECONDS >= 600
    assert SILENCE_PAUSE_SECONDS == 10.0


def test_unbounded_ffmpeg_argv_omits_duration() -> None:
    argv = capture_argv(
        "ffmpeg", "/usr/bin/ffmpeg", Path("/tmp/b.wav"), 60, "darwin", unbounded=True
    )
    assert "-t" not in argv
    assert argv[-1] == "/tmp/b.wav"


def test_default_stop_file_under_data_dir(paths: VoicePaths) -> None:
    from digivoice.capture import DEFAULT_STOP_FILE_NAME, default_stop_file

    stop = default_stop_file(paths)
    assert stop == Path(paths.data_dir) / DEFAULT_STOP_FILE_NAME


def test_early_stop_via_stop_file_with_real_subprocess(
    tmp_path: Path, paths: VoicePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fake recorder ignores mic; exits on SIGINT after writing the wav."""
    import threading
    import time

    from digivoice.capture import record
    from digivoice.runner import run_command

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "sox"
    # argv shape: sox -q -d -r … -c … -b … OUT.wav  (unbounded, no trim)
    script.write_text(
        """#!/bin/sh
out=""
for arg in "$@"; do
  case "$arg" in
    *.wav) out="$arg" ;;
  esac
done
[ -n "$out" ] || exit 2
# Model the measured cold /bin/sh spawn (~247 ms): SIGINT arriving before the
# trap below is installed would kill sh on its default disposition.
sleep 0.3
trap 'printf "RIFF0000WAVEfmt " > "$out"; exit 0' INT TERM
# Announce readiness only once the trap is installed, so the harness never
# signals a child that would still die on SIGINT's default disposition.
[ -n "$DVO_FAKE_READY" ] && printf ready > "$DVO_FAKE_READY"
# Stay alive until signal; safety for the test harness.
i=0
while [ "$i" -lt 200 ]; do
  i=$((i + 1))
  sleep 0.05
done
printf "RIFF0000WAVEfmt " > "$out"
exit 0
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    stop = tmp_path / "dict.stop"
    ready = tmp_path / "recorder.ready"
    # The child inherits os.environ; this is where it writes its ready marker.
    monkeypatch.setenv("DVO_FAKE_READY", str(ready))
    probe = FakeProbe(commands={"sox": str(script)})

    def _touch_later() -> None:
        # Wait for the child to install its SIGINT trap, never a fixed sleep:
        # a cold /bin/sh spawn can outlast any constant and lose the race.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and not ready.exists():
            time.sleep(0.01)
        stop.write_text("stop\n", encoding="utf-8")

    threading.Thread(target=_touch_later, daemon=True).start()
    result = record(
        paths,
        probe,
        run_command,
        mode="toggle",
        seconds=30,
        platform="linux",
        stop_file=stop,
        early_stop=True,
    )
    assert Path(result.wav_path).is_file()
    assert result.stopped_early is True
    assert result.tool == "sox"
    assert not stop.exists()  # cleared after stop

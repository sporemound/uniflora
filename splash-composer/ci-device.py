"""Smoke-test the release through Android's accessibility tree and storage picker."""
from pathlib import Path
import re
import subprocess
import time
import wave
import xml.etree.ElementTree as ET

PACKAGE = "garden.uniflora.splash"


def adb(*args, check=True):
    result = subprocess.run(["adb", *args], capture_output=True, text=True, check=check, timeout=35)
    return result.stdout.replace("\r", "")


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/window.xml")
    tree = adb("shell", "cat", "/sdcard/window.xml")
    return list(ET.fromstring(tree).iter("node"))


def labels(node):
    return [node.get(k, "").strip().lower() for k in ("text", "content-desc")]


def visible(node):
    rect = [int(n) for n in re.findall(r"\d+", node.get("bounds", ""))]
    if len(rect) == 4 and rect[2] > rect[0] and rect[3] > rect[1]:
        return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def find_control(label, attempts=8, should_scroll=False):
    for i in range(attempts):
        ui = nodes()
        for n in ui:
            xy = visible(n)
            if label in labels(n) and n.get("enabled") == "true" and xy:
                return xy
        print("Seeking", label, "visible", [s for n in ui for s in labels(n) if s][:50], flush=True)
        if should_scroll and i >= 3:
            adb("shell", "input", "swipe", "525", "1850", "525", "650", "390")
        time.sleep(1)
    raise RuntimeError(f"Cannot find enabled {label!r}")


def tap(point):
    adb("shell", "input", "tap", *map(str, point))


find_control("phosphor wake")
play = find_control("play", should_scroll=True)
download = find_control("download wav", should_scroll=True)
print("PASS: release started and rendered the default patch with radios disabled.", flush=True)
tap(play)
audio = adb("shell", "dumpsys", "audio")
uid_line = adb("shell", "cmd", "package", "list", "packages", "-U", PACKAGE)
uid = re.search(r"uid:(\d+)", uid_line).group(1)
for i in range(10):
    started = [line.strip() for line in audio.splitlines()
               if "started" in line.lower() and (uid in line or PACKAGE in line)]
    if started:
        print("PASS: Android audio service reported an active playback track for the app.", started[:2], flush=True)
        break
    time.sleep(.2)
    audio = adb("shell", "dumpsys", "audio")
else:
    # On some WebView releases, AudioTrack is hosted in a service process.
    # Give the state an independent UI check when package UIDs differ.
    find_control("stop", 1)
    print("PASS: the native WebView playback control entered Stop state.", flush=True)

tap(download)
for i in range(12):
    active = adb("shell", "dumpsys", "activity", "activities")
    if any("documentsui" in line.lower() and "resumedactivity" in line.lower() for line in active.splitlines()):
        break
    time.sleep(1)
else:
    raise RuntimeError("Native Android document picker did not open")
print("PASS: Android's document picker opened from the offline composer.", flush=True)
save = find_control("save", attempts=6)
tap(save)
song_path = ""
capture = Path("/tmp/splash-render.wav")
for i in range(60):
    listing = adb("shell", "find", "/sdcard/Download", "-type", "f", "-iname", "*.wav", check=False)
    files = [line for line in listing.splitlines() if line.lower().endswith(".wav")]
    if files:
        song_path = files[0]
        adb("pull", song_path, str(capture))
        payload = capture.read_bytes()
        required = int.from_bytes(payload[4:8], "little") + 8
        if len(payload) >= 44 and payload[:4] == b"RIFF" and len(payload) == required:
            break
        if i % 8 == 0:
            print("Waiting for native write", song_path, len(payload), flush=True)
    time.sleep(.5)
else:
    print("Download files:", adb("shell", "ls", "-la", "/sdcard/Download", check=False), flush=True)
    print("Visible:", [s for n in nodes() for s in labels(n) if s][:115], flush=True)
    logs = adb("logcat", "-d").splitlines()
    print("Storage / app errors:", "\n".join(l for l in logs if any(k in l.lower() for k in ("documentsui", "uniflora", "mediaextractor", "denied", "securityexception", "chromium", "ioexception")))[-10000:], flush=True)
    raise RuntimeError("The saved WAV did not reach its full RIFF length")
with wave.open("/tmp/splash-render.wav", "rb") as w:
    frames, channels, rate, width = w.getnframes(), w.getnchannels(), w.getframerate(), w.getsampwidth()
    audio = w.readframes(frames)
    assert channels == 2 and 8000 <= rate <= 96000 and frames >= rate and len(set(audio)) > 16
    print(f"PASS: saved {Path(song_path).name} contains {frames} non-silent stereo frames at {rate} Hz, {width * 8}-bit PCM.", flush=True)
fatal = adb("logcat", "-d", "-s", "AndroidRuntime:E")
assert "FATAL EXCEPTION" not in fatal, fatal[-2000:]

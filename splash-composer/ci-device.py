"""Drive the installed release through Android's accessibility tree, document provider and audio service."""
from pathlib import Path
import io
import re
import subprocess
import time
import wave
import xml.etree.ElementTree as ET

PACKAGE = "garden.uniflora.splash"


def adb(*args, check=True):
    return subprocess.run(["adb", *args], check=check, capture_output=True, timeout=45,
                          text=True).stdout.replace("\r", "")


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/window.xml")
    return list(ET.fromstring(adb("shell", "cat", "/sdcard/window.xml")).iter("node"))


def values(n):
    return {n.get(k, "").strip().lower() for k in ("text","content-desc","resource-id")} - {""}


def xy(n):
    p = [int(v) for v in re.findall(r"-?\d+", n.get("bounds",""))]
    if len(p) == 4 and p[2] > p[0] and p[3] > p[1]:
        return (str((p[0]+p[2])//2), str((p[1]+p[3])//2))


def swipe(d):
    y1, y2 = (1700,820) if d > 0 else (820,1700)
    adb("shell","input","swipe","405",str(y1),"405",str(y2),"350")


def go_top():
    for _ in range(4):
        adb("shell","input","swipe","400","400","400","1800","110")


def find(name, matcher, scroll=0, tries=10):
    for i in range(tries):
        ui=nodes()
        for n in ui:
            if n.get("enabled") == "true" and xy(n) and matcher(n):
                return n
        if i == 0 or i+1 == tries:
            print("Seeking",name,[(n.get("class","").split(".")[-1],sorted(values(n)),n.get("bounds")) for n in ui if values(n) and xy(n)][:65],flush=True)
        if scroll and i < tries-3:
            swipe(scroll)
        else:
            time.sleep(.5)
    raise RuntimeError(f"Android control unavailable: {name}")


def named(name, scroll=0, tries=10):
    return find(name,lambda n: name.lower() in values(n),scroll,tries)


def tap(n):
    adb("shell","input","tap",*xy(n))


def wait_picker():
    for _ in range(25):
        active = adb("shell","dumpsys","activity","activities").lower()
        if any("resumedactivity" in line and "documentsui" in line for line in active.splitlines()):
            return
        time.sleep(.5)
    raise RuntimeError("Android document picker did not open")


def saved_wav(name,seconds,width,rate):
    go_top()
    tap(named("download wav", tries=28))
    wait_picker()
    tap(named("save"))
    path = Path("/tmp/"+name+".wav")
    for i in range(60):
        output=adb("shell","find","/sdcard/Download","-type","f","-iname","*.wav")
        files=[x for x in output.splitlines() if x.lower().endswith(".wav")]
        if files:
            assert len(files) == 1, files
            song=files[0]
            adb("pull",song,str(path))
            data=path.read_bytes()
            if len(data) >= 44 and data.startswith(b"RIFF") and int.from_bytes(data[4:8],"little")+8 == len(data):
                with wave.open(io.BytesIO(data)) as w:
                    assert (w.getnframes(),w.getnchannels(),w.getsampwidth(),w.getframerate()) == (round(seconds*rate),2,width,rate), w.getparams()
                    frames=w.readframes(w.getnframes())
                    assert len(set(frames)) > 16
                print(f"PASS: {name} saved through Android Downloads, {seconds}s, stereo, {width*8}-bit, {rate} Hz, {len(data):,} bytes.",flush=True)
                # Remove this test output before the next export so DocumentsUI cannot overwrite a previous case.
                adb("shell","rm",song)
                return frames
        time.sleep(.5)
    raise RuntimeError("WAV did not reach the full RIFF byte length")


def test():
    named("phosphor wake")
    n=find("Total duration field",lambda n: "duration-seconds" in values(n) or
           n.get("class","").endswith("EditText") and any("total duration" in label or label=="7.6" for label in values(n)),scroll=1)
    tap(n)
    adb("shell","input","keycombination","KEYCODE_CTRL_LEFT","KEYCODE_A")
    adb("shell","input","text","4.5")
    adb("shell","input","keyevent","KEYCODE_ENTER")
    print("After committing duration", [sorted(values(n)) for n in nodes() if xy(n) and any("4.5" in label for label in values(n))], flush=True)
    dry=saved_wav("dry",4.5,1,22050)
    go_top()
    enable=find("Enable glitch",lambda n: any("enable glitch" in label or "glitch-enabled" in label for label in values(n)),scroll=1,tries=17)
    tap(enable)
    # The post-toggle reroll button is disabled whenever processing is bypassed.
    enabled=named("new pattern",scroll=1)
    assert enabled.get("enabled") == "true"
    wet=saved_wav("wet",4.5,1,22050)
    differing=sum(a!=b for a,b in zip(dry,wet))
    assert differing>100, f"Dry and processed signals only differed in {differing} samples"
    print(f"PASS: changing the glitch switch in the original editor changed {differing:,} PCM sample values.",flush=True)
    go_top()
    tap(named("open patch",scroll=-1))
    wait_picker()
    choose=lambda n: any('maximum.splash.json' in s for s in values(n)) and n.get('enabled')=='true'
    current=nodes()
    if not any(choose(n) and xy(n) for n in current):
        nav=find('Show roots',lambda n: any('show roots' in s or 'show locations' in s or s.endswith('drawer_layout') and n.get('clickable')=='true' for s in values(n)),tries=2)
        tap(nav)
        tap(named("downloads"))
    tap(find("Maximum patch document",choose,tries=10))
    go_top()
    named("maximum",tries=12)
    saved_wav("max",60,2,44100)
    assert "FATAL EXCEPTION" not in adb("logcat","-d","-s","AndroidRuntime:E")


if __name__=="__main__":
    try:
        test()
    except Exception:
        print("APP UI", [(sorted(values(n)),n.get("bounds")) for n in nodes() if values(n) and xy(n)][:120],flush=True)
        print("ERRORS",adb("logcat","-d","-s","AndroidRuntime:E","chromium:E","ActivityTaskManager:I","ActivityManager:I")[-10000:],flush=True)
        raise

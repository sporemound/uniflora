"""Drive the installed release through Android's accessibility tree, document provider and audio service."""
from pathlib import Path
import io
import re
import subprocess
import time
import traceback
import unicodedata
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


def launch():
    adb("shell","am","start","-W","-n",PACKAGE+"/.SplashActivity")


def find(name, matcher, scroll=0, tries=12):
    resumed=False
    for i in range(tries):
        ui=nodes()
        entries={s for n in ui for s in values(n)}
        if "pixel launcher isn't responding" in entries:
            close=next(n for n in ui if "android:id/aerr_close" in values(n))
            tap(close)
            launch()
            continue
        if not resumed and any("nexuslauncher:id/" in e for e in entries):
            launch()
            resumed=True
            continue
        hits=[n for n in ui if xy(n) and matcher(n)]
        for n in hits:
            if n.get("enabled")=="true":
                return n
        if i == 0 or i+1 == tries:
            print("Seeking",name,[(n.get("class","").split(".")[-1],sorted(values(n)),n.get("bounds")) for n in ui if values(n) and xy(n)][:65],flush=True)
        if hits or not scroll:
            time.sleep(.5)
        elif i == tries//2:
            go_top()
        else:
            swipe(scroll)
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
    tap(named("download wav",scroll=1,tries=28))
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


def fresh_case():
    for path in adb("shell","find","/sdcard/Download","-type","f","-iname","*.wav").splitlines():
        if path: adb("shell","rm",path)
    adb("shell","pm","clear",PACKAGE)
    launch()
    named("load performance",scroll=1,tries=15)
    go_top()


def choose_packet():
    choice=find("Performance select",lambda n: n.get("class","").split(".")[-1]=="View" and
                any(v=="performance" or v.endswith(", performance") or v=="performance-select" for v in values(n)),scroll=1)
    print("Performance control",choice.attrib,flush=True)
    tap(choice)
    packet=lambda n:any("packet seance" in unicodedata.normalize("NFKD",v).encode("ascii","ignore").decode() for v in values(n))
    menu=nodes()
    option=next((n for n in menu if packet(n) and xy(n)),None)
    if option is not None:
        tap(option)
    else:
        # The activity's WebView can expose the background AX tree while its
        # select popup owns keyboard focus. Step to the second preset.
        print("Selecting second option with Android keyboard",flush=True)
        adb("shell","input","keyevent","KEYCODE_DPAD_DOWN")
        adb("shell","input","keyevent","KEYCODE_ENTER")
    tap(named("load performance",scroll=1))
    go_top()
    # The selected option alone does not prove the patch was loaded. Require the
    # monitor's heading (Android exposes a WebView heading as static text).
    find("Packet Séance monitor",lambda n: n.get("class","").endswith("TextView") and packet(n),scroll=1,tries=12)
    print("PASS: Packet Séance loaded from the performance selector.",flush=True)


def set_duration():
    go_top()
    n=find("Total duration field",lambda n: n.get("class","").endswith("EditText") and
           any("total duration" in label or "duration-seconds" in label for label in values(n)),scroll=1)
    tap(n)
    adb("shell","input","keycombination","KEYCODE_CTRL_LEFT","KEYCODE_A")
    adb("shell","input","text","4.5")
    adb("shell","input","keyevent","KEYCODE_ENTER")
    print("After committing duration",[sorted(values(n)) for n in nodes() if xy(n) and any("4.5" in label for label in values(n))],flush=True)


def short_case():
    choose_packet()
    set_duration()
    wet=saved_wav("Packet-processed",4.5,1,22050)
    go_top()
    check=find("Enable glitch",lambda n: n.get("class","").endswith("CheckBox") and
               any("enable glitch" in label or "glitch-enabled" in label for label in values(n)),scroll=1,tries=18)
    assert check.get("checked")=="true",check.attrib
    tap(check)
    dry=saved_wav("Packet-bypassed",4.5,1,22050)
    differing=sum(a!=b for a,b in zip(dry,wet))
    assert differing>100, f"Dry and processed signals only differed in {differing} samples"
    print(f"PASS: bypassing Packet Séance in the editor changed {differing:,} PCM samples.",flush=True)


def open_fixture(filename,title):
    go_top()
    tap(named("open patch",scroll=-1))
    wait_picker()
    choose=lambda n: any(filename.lower() in s for s in values(n)) and n.get("enabled")=="true"
    current=nodes()
    if not any(choose(n) and xy(n) for n in current):
        nav=find('Show roots',lambda n: any('show roots' in s or 'show locations' in s or s.endswith('drawer_layout') and n.get('clickable')=='true' for s in values(n)),tries=2)
        tap(nav)
        tap(named("downloads"))
    tap(find(filename,choose,scroll=1,tries=10))
    go_top()
    named(title,scroll=1,tries=12)


def max_case():
    open_fixture("Maximum.splash.json","maximum")
    saved_wav("max",60,2,44100)


def packet_import_case():
    open_fixture("PacketWet.splash.json","packet wet")
    wet=saved_wav("imported-packet-processed",4.5,1,22050)
    open_fixture("PacketDry.splash.json","packet dry")
    dry=saved_wav("imported-packet-bypassed",4.5,1,22050)
    different=sum(a!=b for a,b in zip(wet,dry))
    assert different>100, different
    print(f"PASS: two imported Packet Séance patches of identical score and duration produced {different:,} differing PCM sample values under processed and bypassed settings.",flush=True)


if __name__=="__main__":
    errors=[]
    for name,case in [("imported Packet A/B",packet_import_case),("performance & custom duration",short_case),("maximum export",max_case)]:
        print("Running",name,flush=True)
        try:
            fresh_case()
            case()
        except Exception as exc:
            errors.append((name,repr(exc)))
            traceback.print_exc()
            print("APP UI",[(sorted(values(n)),n.get("bounds")) for n in nodes() if values(n) and xy(n)][:120],flush=True)
            print("ERRORS",adb("logcat","-d","-s","AndroidRuntime:E","chromium:E","ActivityTaskManager:I","ActivityManager:I")[-10000:],flush=True)
    if errors:
        raise RuntimeError(errors)
    assert "FATAL EXCEPTION" not in adb("logcat","-d","-s","AndroidRuntime:E")

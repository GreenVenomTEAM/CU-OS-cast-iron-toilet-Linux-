import json, re, shutil, socket, subprocess, time
from pathlib import Path

QMP = "/tmp/cu-os-qmp.sock"
SCREEN = Path("out/boot-test/desktop.ppm")
OCR = Path("out/boot-test/display-ocr.txt")
SERIAL = Path("out/boot-test/serial.log")

class QMPClient:
    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                self.s.connect(QMP)
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("QMP socket did not become available")
        self.f = self.s.makefile("rwb", buffering=0)
        self.f.readline()
        self.command("qmp_capabilities")

    def command(self, name, args=None):
        payload = {"execute": name}
        if args is not None:
            payload["arguments"] = args
        self.f.write((json.dumps(payload) + "\\r\\n").encode())
        while True:
            line = self.f.readline()
            if not line:
                raise RuntimeError("QMP connection closed")
            msg = json.loads(line)
            if "return" in msg:
                return msg["return"]
            if "error" in msg:
                raise RuntimeError("QMP error: " + repr(msg["error"]))

    def key(self, key):
        self.command("human-monitor-command", {"command-line": "sendkey " + key})
        time.sleep(0.12)

    def type_text(self, value):
        for ch in value:
            if ch.isalpha() and ch.isupper():
                self.key("shift-" + ch.lower())
            elif ch.isalnum():
                self.key(ch.lower())
            elif ch == "-":
                self.key("minus")
            elif ch == "_":
                self.key("shift-minus")
            else:
                raise RuntimeError("Unsupported test key: " + repr(ch))

    def enter(self):
        self.key("ret")

    def screenshot(self):
        self.command("screendump", {"filename": str(SCREEN)})
        result = subprocess.run(
            ["tesseract", str(SCREEN), "stdout"],
            check=False, capture_output=True, text=True
        )
        OCR.write_text(result.stdout)
        return result.stdout

    def close(self):
        self.s.close()

q = QMPClient()

def wait_for(pattern, label, timeout=180):
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = q.screenshot()
        if re.search(pattern, last, re.IGNORECASE):
            print("Detected stage:", label)
            print(last[:1800])
            return last
        time.sleep(3)
    raise RuntimeError(
        f"Timed out waiting for {label}. Last OCR:\\n{last}\\n"
        f"Serial tail:\\n{SERIAL.read_text(errors='replace')[-6000:] if SERIAL.exists() else 'missing'}"
    )

try:
    # Firstboot script runs passwd for the administrator, then creates guest
    # without invoking passwd. Use disposable credentials only inside CI.
    wait_for(r"Username\\s*:", "firstboot username prompt")
    q.type_text("cuosqa")
    q.enter()

    wait_for(r"N[e][uw] password\\s*:", "administrator password prompt")
    q.type_text("cuosqa2026")
    q.enter()

    wait_for(r"Retype\\s+new\\s+password\\s*:", "administrator password confirmation")
    q.type_text("cuosqa2026")
    q.enter()

    completed = wait_for(r"Accounts\\s+created", "firstboot account creation complete", timeout=240)
    if re.search(r"guest.{0,30}password\\s*:", completed, re.IGNORECASE):
        raise RuntimeError("Firstboot unexpectedly requested a guest password")

    # Wait for LightDM after firstboot exits, then authenticate.
    greeter = wait_for(r"Log\\s*In|Select\\s*User|Password", "LightDM greeter", timeout=240)
    time.sleep(8)
    before_login = q.screenshot()
    print("=== DISPLAY BEFORE TEST LOGIN ===")
    print(before_login[:1800])
    q.type_text("cuosqa2026")
    q.enter()

    deadline = time.time() + 240
    last = ""
    stable_desktop_frames = 0
    while time.time() < deadline:
        last = q.screenshot()
        greeter_visible = re.search(
            r"Log\\s*In|Select\\s*User|Password", last, re.IGNORECASE
        )
        panel_visible = re.search(r"archiso", last, re.IGNORECASE)
        desktop_marker = re.search(
            r"\\b(Home|Trash|File\\s+System|Applications|Terminal)\\b",
            last, re.IGNORECASE
        )
        if panel_visible and desktop_marker and not greeter_visible:
            stable_desktop_frames += 1
            if stable_desktop_frames >= 3:
                shutil.copy2(SCREEN, "out/boot-test/post-login.ppm")
                Path("out/boot-test/post-login-ocr.txt").write_text(last)
                print("SUCCESS: authenticated XFCE desktop persisted for three screenshots.")
                print(last[:1800])
                break
        else:
            stable_desktop_frames = 0
        time.sleep(3)
    else:
        shutil.copy2(SCREEN, "out/boot-test/post-login-timeout.ppm")
        Path("out/boot-test/post-login-timeout-ocr.txt").write_text(last)
        raise RuntimeError(
            "Could not verify an authenticated XFCE desktop. Last screen OCR:\\n" + last +
            "\\nSerial tail:\\n" +
            (SERIAL.read_text(errors="replace")[-10000:] if SERIAL.exists() else "missing")
        )
    print("SUCCESS: firstboot completed and authenticated XFCE desktop was detected.")
finally:
    q.close()

import json, os, re, shutil, socket, subprocess, time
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
        self.f.readline()  # greeting
        self.command("qmp_capabilities")

    def command(self, name, args=None):
        payload = {"execute": name}
        if args is not None:
            payload["arguments"] = args
        self.f.write((json.dumps(payload) + "\r\n").encode())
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
        self.command("human-monitor-command", {
            "command-line": "sendkey " + key
        })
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
        f"Timed out waiting for {label}. Last OCR:\n{last}\n"
        f"Serial tail:\n{SERIAL.read_text(errors='replace')[-6000:] if SERIAL.exists() else 'missing'}"
    )

try:
    # Firstboot wizard: use disposable credentials only inside CI.
    wait_for(r"Username\s*:", "firstboot username prompt")
    q.type_text("cuosqa")
    q.enter()

    # OCR may read the final 'w' in "New" as 'u' (Neu).
    wait_for(r"N[e][uw] password\s*:", "administrator password prompt")
    q.type_text("cuosqa2026")
    q.enter()
    wait_for(r"Retype", "administrator password confirmation")
    q.type_text("cuosqa2026")
    q.enter()

    # Guest is intentionally passwordless: there must be no second passwd prompt.
    # Wait directly for completion; a guest-password prompt is a regression.
    completed = wait_for(r"Accounts created", "firstboot account creation complete", timeout=240)
    if re.search(r"(?:choose|set|enter).{0,30}(?:guest|password)|guest.{0,20}password\s*:", completed, re.IGNORECASE):
        raise RuntimeError("Firstboot unexpectedly displayed guest-password instructions")

    # Wait until LightDM has switched from tty1 to its greeter before CI login.
    time.sleep(10)
    print("=== DISPLAY BEFORE TEST LOGIN ===")
    print(q.screenshot()[:1800])
    q.type_text("cuosqa2026")
    q.enter()

    # XFCE's panel in the releng live image does not necessarily contain an
    # "Applications" launcher. Its centered hostname item is "archiso".
    # A successful session removes the LightDM greeter (including its Log In button)
    # while the XFCE panel remains visible. Do not mistake the greeter's top panel
    # for a logged-in desktop.
    deadline = time.time() + 240
    last = ""
    stable_desktop_frames = 0
    while time.time() < deadline:
        last = q.screenshot()
        greeter_visible = re.search(
            r"Log\\s*In|Select\\s*User|Password", last, re.IGNORECASE
        )
        panel_visible = re.search(r"archiso", last, re.IGNORECASE)
        # A panel hostname alone is also present on the LightDM greeter.
        # Require a desktop-only label as independent evidence of an XFCE session.
        desktop_marker = re.search(
            r"\\b(Home|Trash|File\\s+System|Applications|Terminal)\\b",
            last, re.IGNORECASE
        )
        if panel_visible and desktop_marker and not greeter_visible:
            stable_desktop_frames += 1
            if stable_desktop_frames >= 3:
                shutil.copy2(SCREEN, "out/boot-test/post-login.ppm")
                Path("out/boot-test/post-login-ocr.txt").write_text(last)
                print("SUCCESS: XFCE desktop markers persisted for three consecutive screenshots.")
                print(last[:1800])
                break
        else:
            stable_desktop_frames = 0
        time.sleep(3)
    else:
        shutil.copy2(SCREEN, "out/boot-test/post-login-timeout.ppm")
        Path("out/boot-test/post-login-timeout-ocr.txt").write_text(last)
        raise RuntimeError(
            "Could not verify an authenticated XFCE desktop. "
            "Required: archiso panel label plus a desktop-only label "
            "(Home/Trash/File System/Applications/Terminal), with no LightDM greeter text. "
            "Last screen OCR:\\n" + last + "\\nSerial tail:\\n" +
            (SERIAL.read_text(errors="replace")[-10000:] if SERIAL.exists() else "missing")
        )
    print("SUCCESS: firstboot completed and a persistent XFCE desktop was detected.")
finally:
    q.close()

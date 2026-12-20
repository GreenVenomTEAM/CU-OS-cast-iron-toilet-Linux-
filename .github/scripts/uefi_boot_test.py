import json, os, re, socket, subprocess, time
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

def wait_for_count(pattern, expected, label, timeout=180):
    deadline = time.time() + timeout
    last = ""
    count = 0
    while time.time() < deadline:
        last = q.screenshot()
        count = len(re.findall(pattern, last, re.IGNORECASE))
        if count >= expected:
            print(f"Detected stage: {label} (matches={count})")
            print(last[:1800])
            return last
        time.sleep(3)
    raise RuntimeError(f"Timed out waiting for {label}; saw {count} matches. Last OCR:\n{last}")

try:
    # Firstboot wizard: use disposable credentials only inside CI.
    wait_for(r"Username\s*:", "firstboot username prompt")
    q.type_text("cuosqa")
    q.enter()

    wait_for_count(r"N[e][wu] password\s*:", 1, "administrator password prompt")
    q.type_text("cuosqa2026")
    q.enter()
    wait_for_count(r"Retype N[e][wu] password\s*:", 1, "administrator password confirmation")
    q.type_text("cuosqa2026")
    q.enter()

    wait_for(r"Now choose a password for the guest account", "guest account setup")
    wait_for_count(r"N[e][wu] password\s*:", 2, "guest password prompt")
    q.type_text("guestqa2026")
    q.enter()
    wait_for_count(r"Retype N[e][wu] password\s*:", 2, "guest password confirmation")
    q.type_text("guestqa2026")
    q.enter()

    # Wait until the wizard has finished and LightDM has had time to
    # switch from tty1 to its greeter before sending the CI login.
    wait_for(r"Accounts created", "firstboot account creation complete", timeout=240)
    time.sleep(10)
    print("=== DISPLAY BEFORE TEST LOGIN ===")
    print(q.screenshot()[:1800])
    q.type_text("cuosqa2026")
    q.enter()

    desktop = wait_for(r"Applications", "XFCE desktop panel", timeout=240)
    print("SUCCESS: firstboot completed, LightDM accepted the test login, and XFCE desktop is visible.")
finally:
    q.close()

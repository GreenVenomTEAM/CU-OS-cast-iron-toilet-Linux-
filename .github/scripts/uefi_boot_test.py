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
    # First boot creates the administrator and passwordless guest account.
    prompt = wait_for(r"Username\\s*:", "firstboot username prompt")
    q.type_text("cuosqa")
    q.enter()

    prompt = wait_for(r"Password\\s*:", "firstboot password prompt")
    q.type_text("cuosqa2026")
    q.enter()

    prompt = wait_for(r"Confirm\\s+password\\s*:", "firstboot password confirmation")
    q.type_text("cuosqa2026")
    q.enter()

    wait_for(r"Accounts\\s+created", "firstboot account creation", timeout=120)
    greeter = wait_for(r"Log\\s*In|Password", "LightDM login screen", timeout=240)
    print("Detected LightDM greeter.")
    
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
            r"Log\s*In|Select\s*User|Password", last, re.IGNORECASE
        )
        panel_visible = re.search(r"archiso", last, re.IGNORECASE)
        # A panel hostname alone is also present on the LightDM greeter.
        # Require a desktop-only label as independent evidence of an XFCE session.
        desktop_marker = re.search(
            r"\b(Home|Trash|File\s+System|Applications|Terminal)\b",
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

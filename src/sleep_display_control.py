import os
import socket
import sys


CONTROL_SOCKET = "/run/uconsole-sleep/control.sock"


def request_toggle():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(CONTROL_SOCKET)
        s.sendall(b"toggle\n")


if __name__ == "__main__" and "--request-toggle" in sys.argv:
    request_toggle()
    sys.exit(0)


import uinput
from find_drm_panel import find_drm_panel
from find_framebuffer import find_framebuffer
from find_backlight import find_backlight


DISABLE_POWER_OFF_DRM = os.environ.get("DISABLE_POWER_OFF_DRM") == "yes"
POWER_CONTROL_TRIGGER = os.environ.get("POWER_CONTROL_TRIGGER") or "backlight"
if POWER_CONTROL_TRIGGER not in ("backlight", "powerkey", "manual"):
    raise ValueError(
        "POWER_CONTROL_TRIGGER must be 'backlight', 'powerkey', or 'manual'"
    )

drm_panel_path = find_drm_panel()
framebuffer_path = find_framebuffer()
backlight_path = find_backlight()

if not drm_panel_path:
    raise Exception("there's no matched drm panel")

if not framebuffer_path:
    raise Exception("there's no matched framebuffer")

if not backlight_path:
    raise Exception("there's no matched backlight")

uinput_path = "/dev/uinput"
if not os.path.exists(uinput_path):
    raise FileNotFoundError(f"{file_path} File not found.")

uinput_device = uinput.Device([uinput.KEY_SLEEP, uinput.KEY_WAKEUP])

status_path = os.path.join(backlight_path, "bl_power")


def toggle_display(apply_power_control=True):
    global drm_panel_path
    global framebuffer_path
    global backlight_path
    global uinput_device
    global status_path

    try:
        with open(status_path, "r") as f:
            screen_state = f.read().strip()

        if screen_state == "4":
            # on
            with open(os.path.join(framebuffer_path, "blank"), "w") as f:
                f.write("0")
            with open(os.path.join(backlight_path, "bl_power"), "w") as f:
                f.write("0")
            if not DISABLE_POWER_OFF_DRM:
                with open(os.path.join(drm_panel_path, "status"), "w") as f:
                    f.write("detect")
            uinput_device.emit_click(uinput.KEY_WAKEUP)
        else:
            # off
            if not DISABLE_POWER_OFF_DRM:
                with open(os.path.join(drm_panel_path, "status"), "w") as f:
                    f.write("off")
            with open(os.path.join(framebuffer_path, "blank"), "w") as f:
                f.write("1")
            with open(os.path.join(backlight_path, "bl_power"), "w") as f:
                f.write("4")

        print(f"panel status: {screen_state} to {'0' if screen_state == '4' else '4'}")

        if apply_power_control and POWER_CONTROL_TRIGGER == "manual":
            from sleep_power_control import control_by_current_screen_state

            control_by_current_screen_state()

    except Exception as e:
        print(f"error occured: {e}")


if __name__ == "__main__":
    toggle_display()

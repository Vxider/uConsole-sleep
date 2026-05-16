import errno
import os
import socket
import time
import inotify.adapters
import inotify.constants

# from find_drm_panel import find_drm_panel
from find_backlight import find_backlight
from find_internal_kb import find_internal_kb

CONTROL_SOCKET = "/run/uconsole-sleep/control.sock"
SAVING_CPU_FREQ = os.environ.get("SAVING_CPU_FREQ")
DISABLE_POWER_OFF_KB = os.environ.get("DISABLE_POWER_OFF_KB") == "yes"
DISABLE_CPU_MIN_FREQ = os.environ.get("DISABLE_CPU_MIN_FREQ") == "yes"
POWER_CONTROL_TRIGGER = os.environ.get("POWER_CONTROL_TRIGGER") or "backlight"
if POWER_CONTROL_TRIGGER not in ("backlight", "powerkey", "manual"):
    raise ValueError(
        "POWER_CONTROL_TRIGGER must be 'backlight', 'powerkey', or 'manual'"
    )

backlight_path = None
kb_device_path = None
kb_device_id = None
usb_driver_path = "/sys/bus/usb/drivers/usb"
cpu_policy_path = "/sys/devices/system/cpu/cpufreq/policy0"
saving_cpu_freq_min = None
saving_cpu_freq_max = None
default_cpu_freq_min = None
default_cpu_freq_max = None
backlight_bl_path = None
initialized = False


def control_by_state(state):
    global kb_device_path
    global kb_device_id
    global usb_driver_path
    global cpu_policy_path

    if state:
        if not DISABLE_CPU_MIN_FREQ:
            with open(os.path.join(cpu_policy_path, "scaling_max_freq"), "w") as f:
                f.write(default_cpu_freq_max)
            print(f"cpu freq max: {default_cpu_freq_max}")
            with open(os.path.join(cpu_policy_path, "scaling_min_freq"), "w") as f:
                f.write(default_cpu_freq_min)
            print(f"cpu freq min: {default_cpu_freq_min}")
        if not DISABLE_POWER_OFF_KB:
            try:
                with open(os.path.join(usb_driver_path, "bind"), "w") as f:
                    f.write(kb_device_id)
                print("kb power state: bind")
            except OSError as e:
                if e.errno != errno.EBUSY:
                    raise
                print("kb power state: already bound")
        with open(os.path.join(kb_device_path, "power/control"), "w") as f:
            f.write("on")
    else:
        if DISABLE_POWER_OFF_KB:
            # Only set autosuspend when not unbinding — unbinding handles power-off
            # and writing "auto" with autosuspend_delay_ms=0 before unbind triggers
            # a failed USB suspend (EPROTO, error -71).
            with open(os.path.join(kb_device_path, "power/control"), "w") as f:
                f.write("auto")
        else:
            try:
                with open(os.path.join(usb_driver_path, "unbind"), "w") as f:
                    f.write(kb_device_id)
                print("kb power state: unbind")
            except OSError as e:
                if e.errno != errno.ENODEV:
                    raise
                print("kb power state: already unbound")
        if not DISABLE_CPU_MIN_FREQ:
            with open(os.path.join(cpu_policy_path, "scaling_min_freq"), "w") as f:
                f.write(saving_cpu_freq_min)
            print(f"cpu freq min: {saving_cpu_freq_min}")
            with open(os.path.join(cpu_policy_path, "scaling_max_freq"), "w") as f:
                f.write(saving_cpu_freq_max)
            print(f"cpu freq max: {saving_cpu_freq_max}")


def init_power_control():
    global backlight_path
    global kb_device_path
    global kb_device_id
    global usb_driver_path
    global cpu_policy_path
    global saving_cpu_freq_min
    global saving_cpu_freq_max
    global default_cpu_freq_min
    global default_cpu_freq_max
    global backlight_bl_path
    global initialized

    if initialized:
        return

    backlight_path = find_backlight()
    # drm_panel_path = find_drm_panel()
    kb_device_path = find_internal_kb()
    kb_device_id = os.path.basename(kb_device_path)

    if not backlight_path:
        raise Exception("there's no matched backlight")

    # if not drm_panel_path:
    #    raise Exception("there's no matched drm panel")

    if not kb_device_path:
        raise Exception("there's no matched kb")

    with open(os.path.join(kb_device_path, "power/autosuspend_delay_ms"), "w") as f:
        f.write("0")
        print(f"{kb_device_path}/power/autosuspend_delay_ms = 0")

    if not SAVING_CPU_FREQ:
        with open(os.path.join(cpu_policy_path, "cpuinfo_min_freq"), "r") as f:
            saving_cpu_freq_min = f.read().strip()
            saving_cpu_freq_max = saving_cpu_freq_min
    else:
        saving_cpu_freq_min, saving_cpu_freq_max = SAVING_CPU_FREQ.split(",")
        saving_cpu_freq_min = f"{saving_cpu_freq_min}000"
        saving_cpu_freq_max = f"{saving_cpu_freq_max}000"
    print(f"saving_cpu_freq_min: {saving_cpu_freq_min}")
    print(f"saving_cpu_freq_max: {saving_cpu_freq_max}")

    with open(os.path.join(cpu_policy_path, "scaling_min_freq"), "r") as f:
        default_cpu_freq_min = f.read().strip()
        print(f"default_cpu_freq_min: {default_cpu_freq_min}")

    with open(os.path.join(cpu_policy_path, "scaling_max_freq"), "r") as f:
        default_cpu_freq_max = f.read().strip()
        print(f"default_cpu_freq_max: {default_cpu_freq_max}")

    backlight_bl_path = os.path.join(backlight_path, "bl_power")
    initialized = True


def get_screen_state():
    init_power_control()
    with open(backlight_bl_path, "r") as f:
        return f.read().strip()


def control_by_current_screen_state():
    control_by_state(get_screen_state() != "4")


def monitor_backlight():
    init_power_control()

    screen_state = get_screen_state()

    # drm_enabled_path = os.path.join(drm_panel_path, "enabled")
    # with open(drm_enabled_path, "r") as f:
    #    screen_state = f.read().strip()

    try:
        control_by_state(screen_state != "4")
    #    control_by_state(screen_state != "disabled")
    except Exception as e:
        print(f"Error occurred: {e}, on init. ignored")

    i = inotify.adapters.Inotify()
    i.add_watch(backlight_bl_path, mask=inotify.constants.IN_MODIFY)

    print(f"Monitoring {backlight_bl_path} for changes...")

    last_screen_state = ""
    while True:
        try:
            list(i.event_gen(yield_nones=False, timeout_s=1))

            with open(backlight_bl_path, "r") as f:
                screen_state = f.read().strip()

            if screen_state == last_screen_state:
                continue
            last_screen_state = screen_state

            control_by_state(screen_state != "4")

        except Exception as e:
            print(f"Error occurred: {e}")


def idle_forever():
    init_power_control()
    print(f"POWER_CONTROL_TRIGGER={POWER_CONTROL_TRIGGER}; backlight monitor disabled.")
    while True:
        time.sleep(3600)


def serve_manual_control():
    from sleep_display_control import toggle_display

    init_power_control()
    control_by_current_screen_state()
    socket_dir = os.path.dirname(CONTROL_SOCKET)
    os.makedirs(socket_dir, mode=0o755, exist_ok=True)

    try:
        os.unlink(CONTROL_SOCKET)
    except FileNotFoundError:
        pass

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.bind(CONTROL_SOCKET)
        os.chmod(CONTROL_SOCKET, 0o666)
        s.listen(1)
        print(f"Listening on {CONTROL_SOCKET} for manual display control...")

        while True:
            conn, _ = s.accept()
            with conn:
                command = conn.recv(64).strip()
                if command == b"toggle":
                    toggle_display(apply_power_control=False)
                    control_by_current_screen_state()
                else:
                    print(f"ignored unknown manual control command: {command!r}")


if __name__ == "__main__":
    if POWER_CONTROL_TRIGGER == "manual":
        serve_manual_control()
    elif POWER_CONTROL_TRIGGER == "powerkey":
        idle_forever()
    else:
        monitor_backlight()

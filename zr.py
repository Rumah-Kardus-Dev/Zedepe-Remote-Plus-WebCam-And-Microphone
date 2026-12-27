import ctypes, os, subprocess, sys, time, urllib.request
from pathlib import Path
import pywintypes, servicemanager, win32con, win32event, win32process, win32profile
import win32security, win32service, win32serviceutil, win32ts

NAME, EXE = "ZedepeRemote", sys.executable
DIR = Path(EXE).parent


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)


def healthy():
    try:
        lines = (DIR / "database" / ".env").read_text("utf-8-sig").splitlines()
        port = next((l[5:].strip() for l in lines if l.startswith("PORT=")), "80")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(f"http://127.0.0.1:{port}/ping", timeout=5).read() == b"zedepe"
    except Exception:
        return False


def note(text):
    with open(DIR / "zr.log", "a", encoding="utf-8") as log:
        log.write(f"{time.ctime()} {text}\n")


def spawn(session):
    try:
        token = win32ts.WTSQueryUserToken(session)
    except pywintypes.error:
        return None
    if win32security.GetTokenInformation(token, win32security.TokenElevationType) == 3:
        token = win32security.GetTokenInformation(token, win32security.TokenLinkedToken)
    si = win32process.STARTUPINFO()
    si.lpDesktop = "winsta0\\default"
    flags = win32con.CREATE_NO_WINDOW | win32con.CREATE_UNICODE_ENVIRONMENT
    env = win32profile.CreateEnvironmentBlock(token, False)
    return win32process.CreateProcessAsUser(token, EXE, f'"{EXE}" agent', None, None, False,
                                            flags, env, str(DIR), si)[0]


class Service(win32serviceutil.ServiceFramework):
    _svc_name_ = _svc_display_name_ = NAME

    def __init__(self, args):
        super().__init__(args)
        self.halt = win32event.CreateEvent(None, True, False, None)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self.halt)

    def SvcDoRun(self):
        proc, current, born, checked, fails = None, None, 0, 0, 0
        while win32event.WaitForSingleObject(self.halt, 3000) == win32event.WAIT_TIMEOUT:
            session, now = win32ts.WTSGetActiveConsoleSessionId(), time.time()
            alive = proc and win32process.GetExitCodeProcess(proc) == 259
            if alive and now - born > 60 and now - checked > 20:
                checked = now
                fails = 0 if healthy() else fails + 1
            if alive and session == current and fails < 3:
                continue
            if alive:
                if fails >= 3:
                    note("watchdog: panel not responding, restarting")
                win32process.TerminateProcess(proc, 0)
            try:
                proc = spawn(session)
            except Exception as error:
                proc = None
                note(f"spawn failed: {error}")
            current, born, fails = session, now, 0
        if proc:
            win32process.TerminateProcess(proc, 0)


def stop():
    sh("sc", "stop", NAME)
    sh("sc", "delete", NAME)
    keep = [os.getpid()] + [int(a) for a in sys.argv[2:] if a.isdigit()]
    sh("taskkill", "/F", "/IM", "zr.exe", *[x for pid in keep for x in ("/FI", f"PID ne {pid}")])
    sh("netsh", "advfirewall", "firewall", "delete", "rule", f"name={NAME}")


def running():
    return "RUNNING" in sh("sc", "query", NAME).stdout


def pin_ok():
    for line in (DIR / "database" / ".env").read_text("utf-8-sig").splitlines():
        if line.startswith("PIN="):
            pin = line[4:].strip()
            return pin.isdigit() and len(pin) >= 6
    return False


def start():
    stop()
    sh("netsh", "advfirewall", "firewall", "add", "rule", f"name={NAME}", "dir=in",
       "action=allow", f"program={EXE}", "profile=private")
    sh("sc", "create", NAME, "binPath=", f'"{EXE}" service', "start=", "auto")
    sh("sc", "failure", NAME, "reset=", "60", "actions=", "restart/5000")
    result = sh("sc", "start", NAME)
    print("Zedepe Remote started." if result.returncode == 0 else result.stdout)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "agent":
        log = DIR / "zr.log"
        mode = "a" if log.exists() and log.stat().st_size < 1 << 20 else "w"
        sys.stdout = sys.stderr = open(log, mode, buffering=1, encoding="utf-8")
        import app
        app.main()
    elif cmd == "service":
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(Service)
        servicemanager.StartServiceCtrlDispatcher()
    elif cmd in ("start", "stop", "config"):
        if cmd == "start" and not pin_ok():
            print("PIN must be at least 6 digits. Save it in Notepad, then run zr start again.")
            cmd = "config"
        if not ctypes.windll.shell32.IsUserAnAdmin():
            script = ("$ErrorActionPreference='Stop'; "
                      f"(Start-Process -FilePath '{EXE}' -ArgumentList '{cmd} {os.getpid()}' "
                      "-Verb RunAs -WindowStyle Hidden -PassThru).WaitForExit()")
            if sh("powershell", "-NoProfile", "-Command", script).returncode:
                print("Cancelled: administrator permission was not granted.")
            elif cmd != "config":
                for _ in range(40):
                    if cmd == "stop" or running():
                        break
                    time.sleep(0.25)
                print("Zedepe Remote is running." if running() else "Zedepe Remote is stopped.")
            return
        if cmd == "start":
            start()
        elif cmd == "stop":
            stop()
            print("Zedepe Remote stopped.")
        else:
            subprocess.Popen(["notepad", str(DIR / "database" / ".env")])
    elif cmd == "status":
        lines = (DIR / "database" / ".env").read_text("utf-8-sig").splitlines()
        port = next((l[5:].strip() for l in lines if l.startswith("PORT=")), "80")
        print("Service:", "running" if "RUNNING" in sh("sc", "query", NAME).stdout else "stopped")
        try:
            ok = urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=3).read() == b"zedepe"
        except Exception:
            ok = False
        print(f"Panel on port {port}:", "OK" if ok else f"NOT running (port may be used by another app, see {DIR / 'zr.log'})")
    elif cmd == "uninstall":
        os.startfile(DIR / "unins000.exe")
    else:
        print("Commands: zr start | stop | status | config | uninstall")


main()

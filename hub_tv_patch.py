#!/usr/bin/env python3
"""Installs the new God Remote design and the TV Home bridge on the home server hub.
Safe: backs up the old files, changes nothing if something looks unexpected.
Usage:  curl -sL https://raw.githubusercontent.com/MostGo1/tvhome-releases/main/hub_tv_patch.py | sudo python3 - <TV note key> [TV ip]"""
import os, shutil, subprocess, sys, time, urllib.request

KEY = sys.argv[1] if len(sys.argv) > 1 else ""
TV = sys.argv[2] if len(sys.argv) > 2 else "192.168.100.8"
if not KEY:
    sys.exit("Give the TV note key as the first argument.")

APP = "/opt/hub/app.py"
HTML = "/opt/hub/web/index.html"
REF = sys.argv[3] if len(sys.argv) > 3 else "main"
URL = "https://raw.githubusercontent.com/MostGo1/tvhome-releases/" + REF + "/hub_ui/index.html"

app = open(APP).read()
if "@require_token" not in app or '@app.route("/api/audit")' not in app:
    sys.exit("Unexpected hub files - nothing changed.")

new = urllib.request.urlopen(URL, timeout=30).read().decode("utf-8")
if len(new) < 20000 or 'data-tab' not in new:
    sys.exit("The downloaded design looks wrong - nothing changed.")

stamp = time.strftime("%Y%m%d-%H%M%S")
shutil.copy(APP, APP + ".bak-" + stamp)
shutil.copy(HTML, HTML + ".bak-" + stamp)

if "def api_tv(" not in app:
    route = f'''
# ---- TV Home bridge (God Remote talks to the launcher on the TV, home network only) ----
@app.route("/api/tv/<sub>", methods=["GET", "POST"])
@require_token
def api_tv(sub):
    import json as _json, urllib.request as _u, urllib.error as _e
    paths = {{"status": "/status", "cmd": "/cmd", "photo": "/photo", "note": "/note"}}
    if sub not in paths:
        return jsonify({{"ok": False, "error": "unknown"}}), 404
    url = "http://{TV}:8766" + paths[sub] + "?k={KEY}"
    try:
        req = _u.Request(url, data=(request.get_data() if request.method == "POST" else None),
                         method=request.method)
        with _u.urlopen(req, timeout=25) as r:
            body = r.read()
            if sub in ("status", "cmd"):
                return app.response_class(body, mimetype="application/json")
            return jsonify({{"ok": r.status == 200}})
    except _e.HTTPError as e:
        return jsonify({{"ok": False, "error": "TV said " + str(e.code)}}), 502
    except Exception as e:
        return jsonify({{"ok": False, "error": "TV did not answer"}}), 502

'''
    app = app.replace('@app.route("/api/audit")', route + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

# The adhan sound is uploaded through the same TV bridge: allow one more path (older hubs lack it).
if '"adhan": "/adhan"' not in app and '"note": "/note"}' in app:
    app = app.replace('"note": "/note"}', '"note": "/note", "adhan": "/adhan"}', 1)
    open(APP, "w").write(app)
print("Adhan upload path:", "ready" if '"adhan": "/adhan"' in app else "MISSING")

if "def api_screenrec(" not in app:
    rec = r'''
# ---- Screen recording on a TV through adb (saved only on the phone) ----
_REC = {}

def _rec_ip(raw):
    import ipaddress
    try:
        if ipaddress.ip_address(str(raw or "")).is_private:
            return str(raw)
    except Exception:
        pass
    return None

@app.route("/api/devices/<dev_id>/record", methods=["POST"])
@require_token
def api_screenrec(dev_id):
    import shutil, subprocess
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip"))
    adb = shutil.which("adb")
    if not ip:
        return jsonify({"error": "bad device address"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    try:
        sec = max(5, min(120, int(data.get("seconds") or 15)))
    except Exception:
        sec = 15
    tgt = ip + ":5555"
    try:
        subprocess.run([adb, "connect", tgt], timeout=8, capture_output=True)
        old = _REC.pop(ip, None)
        if old and old.poll() is None:
            old.kill()
        _REC[ip] = subprocess.Popen([adb, "-s", tgt, "shell", "screenrecord",
            "--time-limit", str(sec), "--size", "1280x720", "--bit-rate", "3000000",
            "/sdcard/hubrec.mp4"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return jsonify({"error": "could not start: " + str(e)}), 502
    return jsonify({"ok": True})

@app.route("/api/devices/<dev_id>/record/file")
@require_token
def api_screenrec_file(dev_id):
    import os, shutil, subprocess, tempfile, time as _t
    ip = _rec_ip(request.args.get("ip"))
    adb = shutil.which("adb")
    if not ip or not adb:
        return jsonify({"error": "bad request"}), 400
    p = _REC.get(ip)
    if p:
        try:
            p.wait(timeout=45)
        except Exception:
            return jsonify({"error": "the TV is still recording, try again"}), 504
    _t.sleep(1)
    tgt = ip + ":5555"
    fd, local = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        r = subprocess.run([adb, "-s", tgt, "pull", "/sdcard/hubrec.mp4", local],
                           timeout=60, capture_output=True)
        if r.returncode != 0 or os.path.getsize(local) < 1000:
            return jsonify({"error": "The TV gave no video. Protected apps such as Netflix block recording."}), 502
        data = open(local, "rb").read()
        subprocess.run([adb, "-s", tgt, "shell", "rm", "/sdcard/hubrec.mp4"],
                       timeout=10, capture_output=True)
        return app.response_class(data, mimetype="video/mp4")
    except Exception as e:
        return jsonify({"error": "could not fetch: " + str(e)}), 502
    finally:
        try:
            os.remove(local)
        except Exception:
            pass

'''
    app = app.replace('@app.route("/api/audit")', rec + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_longpress(" not in app:
    lp = r'''
# ---- Real long press of a remote key on a TV (adb input keyevent --longpress) ----
@app.route("/api/devices/<dev_id>/longpress", methods=["POST"])
@require_token
def api_longpress(dev_id):
    import shutil, subprocess
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip"))
    adb = shutil.which("adb")
    codes = {"ok": 23, "back": 4, "home": 3, "menu": 82, "up": 19, "down": 20, "left": 21, "right": 22}
    code = codes.get(str(data.get("key") or ""))
    if not ip or not code:
        return jsonify({"error": "bad request"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    tgt = ip + ":5555"
    try:
        subprocess.run([adb, "connect", tgt], timeout=8, capture_output=True)
        r = subprocess.run([adb, "-s", tgt, "shell", "input", "keyevent", "--longpress", str(code)],
                           timeout=10, capture_output=True)
        if r.returncode != 0:
            return jsonify({"error": "the TV refused the key"}), 502
    except Exception as e:
        return jsonify({"error": "could not send: " + str(e)}), 502
    return jsonify({"ok": True})

'''
    app = app.replace('@app.route("/api/audit")', lp + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_input(" not in app:
    inp = r'''
# ---- Switch the TV input: TV Home (launcher) or an HDMI port (adb, passthrough input) ----
@app.route("/api/devices/<dev_id>/input", methods=["POST"])
@require_token
def api_input(dev_id):
    import re, shutil, subprocess
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip"))
    adb = shutil.which("adb")
    target = str(data.get("target") or "")
    if not ip or not re.fullmatch(r"home|hdmi[1-4]", target):
        return jsonify({"error": "bad request"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    tgt = ip + ":5555"
    try:
        subprocess.run([adb, "connect", tgt], timeout=8, capture_output=True)
        if target == "home":
            cmd = "input keyevent 3"
        else:
            port = target[-1]
            dump = subprocess.run([adb, "-s", tgt, "shell", "dumpsys", "tv_input"],
                                  timeout=15, capture_output=True, text=True).stdout
            m = re.search(r"TvInputHardwareInfo \{id=(\d+), type=9[^}]*hdmi_port=" + port + r"\b", dump)
            if not m:
                return jsonify({"error": "HDMI " + port + " was not found on the TV"}), 404
            cmd = ("am start -a android.intent.action.VIEW -d "
                   "content://android.media.tv/passthrough/"
                   "com.tcl.tvinput%2F.passthroughinput.TvPassThroughService%2FHW" + m.group(1))
        r = subprocess.run([adb, "-s", tgt, "shell", cmd], timeout=10, capture_output=True)
        if r.returncode != 0:
            return jsonify({"error": "the TV refused the switch"}), 502
    except Exception as e:
        return jsonify({"error": "could not switch: " + str(e)}), 502
    return jsonify({"ok": True})

'''
    app = app.replace('@app.route("/api/audit")', inp + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_clean(" not in app:
    cl = r"""
# ---- Clean the TV: trim every app's cache and remove temp files (adb, only when asked) ----
@app.route("/api/devices/<dev_id>/clean", methods=["POST"])
@require_token
def api_clean(dev_id):
    import shutil, subprocess
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip"))
    adb = shutil.which("adb")
    if not ip:
        return jsonify({"error": "bad request"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    tgt = ip + ":5555"
    def sh(cmd, t=60):
        return subprocess.run([adb, "-s", tgt, "shell", cmd], timeout=t, capture_output=True, text=True).stdout
    def free_kb():
        try:
            line = [l for l in sh("df -k /data", 15).splitlines() if l.strip()][-1].split()
            return int(line[3])
        except Exception:
            return -1
    try:
        subprocess.run([adb, "connect", tgt], timeout=8, capture_output=True)
        before = free_kb()
        if before < 0:
            return jsonify({"error": "the TV did not answer (is it on?)"}), 502
        sh("pm trim-caches 999G", 120)
        sh("rm -rf /data/local/tmp/*.apk /data/local/tmp/*.png /data/local/tmp/*.mp4 /sdcard/Android/data/com.mostafa.tvhome/cache/*", 30)
        sh("logcat -c", 10)
        after = free_kb()
    except Exception as e:
        return jsonify({"error": "could not clean: " + str(e)}), 502
    return jsonify({"ok": True, "freed_mb": max(0, (after - before) // 1024), "free_mb": after // 1024})

"""
    app = app.replace('@app.route("/api/audit")', cl + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_reboot(" not in app:
    rb = r"""
# ---- Restart the TV (adb reboot, only when asked) ----
@app.route("/api/devices/<dev_id>/reboot", methods=["POST"])
@require_token
def api_reboot(dev_id):
    import shutil, subprocess
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip"))
    adb = shutil.which("adb")
    if not ip:
        return jsonify({"error": "bad request"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    tgt = ip + ":5555"
    try:
        subprocess.run([adb, "connect", tgt], timeout=8, capture_output=True)
        r = subprocess.run([adb, "-s", tgt, "reboot"], timeout=15, capture_output=True, text=True)
        if r.returncode != 0 and "error" in (r.stdout + r.stderr).lower():
            return jsonify({"error": "the TV did not answer (is it on?)"}), 502
    except Exception as e:
        return jsonify({"error": "could not restart: " + str(e)}), 502
    return jsonify({"ok": True})

"""
    app = app.replace('@app.route("/api/audit")', rb + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_tvpower(" not in app:
    tp = r"""
# ---- Real power state of the TV, and wake or sleep it through adb (the hub's cached state can be stale) ----
@app.route("/api/devices/<dev_id>/tvpower", methods=["GET", "POST"])
@require_token
def api_tvpower(dev_id):
    import shutil, subprocess, socket, re, time as _t
    data = request.get_json(silent=True) or {}
    ip = _rec_ip(data.get("ip") or request.args.get("ip"))
    adb = shutil.which("adb")
    if not ip:
        return jsonify({"error": "bad request"}), 400
    if not adb:
        return jsonify({"error": "adb is not installed on the hub"}), 501
    tgt = ip + ":5555"
    macfile = "/opt/hub/data/tv_mac"
    def reachable(t=1.5):
        try:
            c = socket.create_connection((ip, 5555), timeout=t); c.close(); return True
        except Exception:
            return False
    def mac():
        try:
            out = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True, timeout=3).stdout
            m = re.search(r"lladdr ([0-9a-fA-F:]{17})", out)
            if m:
                open(macfile, "w").write(m.group(1))
                return m.group(1)
        except Exception:
            pass
        try:
            return open(macfile).read().strip() or None
        except Exception:
            return None
    def wol():
        m = mac()
        if not m:
            return False
        pk = bytes.fromhex("ff" * 6 + m.replace(":", "") * 16)
        c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        c.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for b in ("255.255.255.255", ip.rsplit(".", 1)[0] + ".255"):
            for port in (9, 7):
                try:
                    c.sendto(pk, (b, port))
                except Exception:
                    pass
        c.close()
        return True
    def sh(cmd, t=8):
        return subprocess.run([adb, "-s", tgt, "shell", cmd], timeout=t, capture_output=True, text=True).stdout
    def state():
        # off = no answer on the network (unplugged or deep standby), standby = answers but asleep, on = awake
        if not reachable():
            return "off"
        try:
            subprocess.run([adb, "connect", tgt], timeout=6, capture_output=True)
            out = sh("dumpsys power | grep -m1 mWakefulness=")
        except Exception:
            return "unknown"
        mac()
        if "Awake" in out:
            return "on"
        if "Asleep" in out or "Dozing" in out:
            return "standby"
        return "unknown"
    def settle(want, secs):
        end = _t.time() + secs
        st = state()
        while _t.time() < end and (st == "on") != want:
            _t.sleep(1.5)
            st = state()
        return st
    if request.method == "GET":
        return jsonify({"ok": True, "state": state()})
    want = bool(data.get("on"))
    st = state()
    if want:
        if st == "on":
            return jsonify({"ok": True, "state": "on", "message": "The TV is already on"})
        if st == "standby":
            sh("input keyevent 224")
            st = settle(True, 8)
            how = "woken with adb"
        else:
            sent = wol()
            how = "wake-on-LAN sent" if sent else "no wake signal possible"
            st = settle(True, 12)
            if st == "standby":
                sh("input keyevent 224")
                st = settle(True, 8)
        msg = "The TV is on" if st == "on" else "The TV did not answer (" + how + "). Is it plugged in? If it sleeps deeply, use its own remote once."
        return jsonify({"ok": True, "state": st, "message": msg})
    if st == "on":
        sh("input keyevent 223")
        st = settle(False, 6)
        return jsonify({"ok": True, "state": st, "message": "The TV is off" if st != "on" else "The TV did not switch off"})
    return jsonify({"ok": True, "state": st, "message": "The TV is already off" if st in ("standby", "off") else "Could not read the TV state"})

"""
    app = app.replace('@app.route("/api/audit")', tp + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

if "def api_agenda(" not in app:
    ag = r"""
# ---- Agenda drop box: the iPhone sends here (always on); the TV picks it up when it wakes ----
@app.route("/api/agenda", methods=["GET", "POST"])
def api_agenda():
    import json as _json, time as _time, urllib.request as _u
    if request.args.get("k") != "__KEY__":
        return jsonify({"ok": False, "error": "wrong key"}), 403
    store = "/opt/hub/tv_agenda.json"
    if request.method == "GET":
        try:
            return app.response_class(open(store).read(), mimetype="application/json")
        except Exception:
            return jsonify({"ts": 0, "body": "{}"})
    body = request.get_data(as_text=True) or "{}"
    try:
        _json.loads(body)
    except Exception:
        return jsonify({"ok": False, "error": "not JSON"}), 400
    with open(store, "w") as f:
        _json.dump({"ts": int(_time.time()), "body": body}, f)
    delivered = False
    try:  # if the TV is on right now, hand it over at once
        req = _u.Request("http://__TV__:8766/agenda?k=__KEY__", data=body.encode("utf-8"), method="POST")
        with _u.urlopen(req, timeout=4) as r:
            delivered = r.status == 200
    except Exception:
        pass
    return jsonify({"ok": True, "delivered_now": delivered})

""".replace("__KEY__", KEY).replace("__TV__", TV)
    app = app.replace('@app.route("/api/audit")', ag + '@app.route("/api/audit")', 1)
    open(APP, "w").write(app)

open(HTML, "w").write(new)

subprocess.call(["pkill", "-f", "[v]env/bin/python3 app.py"])
time.sleep(1)
subprocess.Popen(["venv/bin/python3", "app.py"], cwd="/opt/hub", stdout=open("/opt/hub/hub.log", "ab"), stderr=subprocess.STDOUT, start_new_session=True)
print("Routes installed:", sum(open(APP).read().count(n) for n in ("def api_tv(", "def api_screenrec(", "def api_screenrec_file(", "def api_longpress(", "def api_input(", "def api_clean(", "def api_reboot(", "def api_tvpower(", "def api_agenda(")), "of 9")
print("Done. Backups end with .bak-" + stamp + ". Open the God Remote app and pull down to reload.")

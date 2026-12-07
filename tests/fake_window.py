"""시험용 앱 창. 받은 인자를 적고, 화면처럼 /api/events에 붙어 있다가 정한 시간 뒤에 닫힌다.

FAKE_WINDOW_LOG: 받은 인자를 적을 파일, FAKE_WINDOW_SECONDS: 붙어 있을 시간,
FAKE_WINDOW_MODE=handoff: 실제 창 프로세스를 따로 띄우고 자신은 바로 끝난다(브라우저가 이미 떠 있는 경우처럼).
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

args = sys.argv[1:]
if args and args[0] == "--child":
    url, secs = args[1], float(args[2])
    end = time.time() + secs
    try:
        with urllib.request.urlopen(url + "/api/events", timeout=0.5) as r:   # 짧게 기다리며 정한 시간이 되면 닫는다
            while time.time() < end:
                try:
                    r.readline()
                except (TimeoutError, OSError):
                    pass
    except Exception:
        pass
    sys.exit(0)

with open(os.environ["FAKE_WINDOW_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(args, ensure_ascii=False) + "\n")
url = next(a.split("=", 1)[1] for a in args if a.startswith("--app="))
secs = os.environ.get("FAKE_WINDOW_SECONDS", "3")
child = [sys.executable, __file__, "--child", url, secs]
if os.environ.get("FAKE_WINDOW_MODE") == "handoff":
    subprocess.Popen(child, start_new_session=True)
    sys.exit(0)
sys.exit(subprocess.call(child))

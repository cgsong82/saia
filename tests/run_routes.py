"""화면(web/index.html)이 서버에 보내는 요청이 모두 서버에 있는 경로와 방식(GET, POST)에 맞는지 본다.
글 없이 부르는 api(경로)는 GET이고, 글을 함께 보내는 api(경로, 글)은 POST다."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
html = (SRC / "web" / "index.html").read_text(encoding="utf-8")
py = (SRC / "saia.py").read_text(encoding="utf-8")
gi, pi = py.index("def do_GET"), py.index("def do_POST")
get_part, post_part = (py[gi:pi], py[pi:]) if gi < pi else (py[gi:], py[pi:gi])
get_routes = set(re.findall(r'u\.path == "(/api/[^"]+)"', get_part)) | set(re.findall(r'u\.path\.startswith\("(/api/[^"]+)"', get_part))
post_routes = set(re.findall(r'u\.path == "(/api/[^"]+)"', post_part))
calls = [(m.group(1), bool(m.group(2))) for m in re.finditer(r'api\("(/api/[^"?]+)[^"]*"\s*(,)?', html)]
bad = [(p, "POST" if body else "GET") for p, body in calls
       if not (p in post_routes if body else (p in get_routes or any(p.startswith(r) for r in get_routes)))]
assert calls and not bad, bad
print(f"화면의 요청 {len(calls)}곳이 모두 서버 경로와 방식에 맞음(GET {len(get_routes)}, POST {len(post_routes)})")
print("경로 시험 통과")

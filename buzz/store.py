"""JSONファイルに分析結果・投稿案・事業情報を保存する。

Render の無料プランはディスクが再起動で消えるので、長く残すなら
Persistent Disk を付けて DATA_DIR をそこに向ける。
"""

import json
import os
import threading
from datetime import datetime

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
_lock = threading.Lock()


def _path(name):
    os.makedirs(DATA_DIR, exist_ok=True)
    return os.path.join(DATA_DIR, f"{name}.json")


def load(name, default=None):
    p = _path(name)
    if not os.path.exists(p):
        return {} if default is None else default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(name, data):
    with _lock:
        tmp = _path(name) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _path(name))


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# --- ユーザーごとの状態 -------------------------------------------------

def get_business(user_id):
    return load("business").get(user_id)


def set_business(user_id, text):
    data = load("business")
    data[user_id] = text
    save("business", data)


def save_report(user_id, topic, videos, report):
    data = load("reports")
    data[user_id] = {"topic": topic, "created_at": now(), "videos": videos, "report": report}
    save("reports", data)


def get_report(user_id):
    return load("reports").get(user_id)


def set_drafts(user_id, drafts):
    data = load("drafts")
    data[user_id] = [{**d, "status": "pending"} for d in drafts]
    save("drafts", data)


def get_drafts(user_id):
    return load("drafts").get(user_id, [])


def update_draft(user_id, index, **fields):
    data = load("drafts")
    drafts = data.get(user_id, [])
    if not (0 <= index < len(drafts)):
        return None
    drafts[index].update(fields)
    save("drafts", data)
    return drafts[index]

"""LINE で受け取った文字をコマンドとして処理する。"""

import threading
import traceback

from . import ai, line_api, store, x_poster, youtube

HELP = """📊 バズ分析アシスタント

【分析】
・バズ分析 → YouTube急上昇を分析
・バズ分析 キーワード → 直近7日の動画を分析
・ショート キーワード → Shortsだけ分析

【結果を見る】
・ランキング → バズ度の上位動画
・投稿案 → SNS投稿案の一覧
・企画 → YouTube企画案

【投稿】
・承認 番号 → 投稿する（Xは自動投稿、他はコピー用に送信）
・却下 番号

【設定】
・事業 説明文 → あなたの事業に合わせた案にする
  例）事業 大阪の整体院。30〜50代の腰痛の人向け"""


def handle(user_id, reply_token, text):
    text = (text or "").strip().replace("　", " ")
    head, _, arg = text.partition(" ")
    arg = arg.strip()

    if head in ("ヘルプ", "help", "使い方"):
        return line_api.reply(reply_token, HELP)

    if head == "事業":
        if not arg:
            cur = store.get_business(user_id)
            return line_api.reply(reply_token, f"今の事業情報:\n{cur or '未登録'}")
        store.set_business(user_id, arg)
        return line_api.reply(reply_token, "事業情報を保存しました。次の分析から反映します。")

    if head in ("バズ分析", "ショート"):
        shorts = head == "ショート"
        if shorts and not arg:
            return line_api.reply(reply_token, "「ショート キーワード」の形で送ってください")
        line_api.reply(reply_token, f"🔍「{arg or 'YouTube急上昇'}」を分析中です…（1分ほどかかります）")
        threading.Thread(target=_run_analysis, args=(user_id, arg, shorts), daemon=True).start()
        return

    if head == "ランキング":
        return line_api.reply(reply_token, _format_ranking(user_id))

    if head == "投稿案":
        return line_api.reply(reply_token, _format_drafts(user_id))

    if head == "企画":
        return line_api.reply(reply_token, _format_ideas(user_id))

    if head in ("承認", "却下"):
        try:
            index = int(arg) - 1
        except ValueError:
            return line_api.reply(reply_token, f"「{head} 1」のように番号を付けてください")
        if head == "却下":
            d = store.update_draft(user_id, index, status="rejected")
            return line_api.reply(reply_token, "却下しました" if d else "その番号の投稿案はありません")
        return line_api.reply(reply_token, _approve(user_id, index))

    return line_api.reply(reply_token, "コマンドが分かりませんでした。\n「ヘルプ」で使い方を表示します。")


def run_analysis(user_id, keyword="", shorts=False):
    """分析して保存し、結果のテキストを返す（LINE以外からも使える）。"""
    if keyword:
        videos = youtube.search(keyword, shorts_only=shorts)
        topic = f"{keyword}（{'Shorts' if shorts else '動画'}・直近7日）"
    else:
        videos = youtube.trending()
        topic = "YouTube急上昇（日本）"
    if not videos:
        return "動画が見つかりませんでした。キーワードを変えてください。"

    report = ai.analyze(videos, topic, business=store.get_business(user_id))
    data = report.model_dump()
    store.save_report(user_id, topic, videos, data)
    store.set_drafts(user_id, data["post_drafts"])
    return _format_report(topic, videos, data)


def _run_analysis(user_id, keyword, shorts):
    try:
        line_api.push(user_id, run_analysis(user_id, keyword, shorts))
    except youtube.YouTubeError as e:
        line_api.push(user_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        line_api.push(user_id, f"⚠️ 分析に失敗しました: {e}")


def _approve(user_id, index):
    drafts = store.get_drafts(user_id)
    if not (0 <= index < len(drafts)):
        return "その番号の投稿案はありません"
    d = drafts[index]
    if d.get("status") == "posted":
        return f"この案は投稿済みです: {d.get('url', '')}"
    if d["platform"] == "X" and x_poster.enabled():
        try:
            url = x_poster.post(d["text"])
        except Exception as e:
            return f"⚠️ {e}"
        store.update_draft(user_id, index, status="posted", url=url, posted_at=store.now())
        return f"✅ Xに投稿しました\n{url}"
    store.update_draft(user_id, index, status="approved", approved_at=store.now())
    return f"✅ 承認しました。{d['platform']}にコピーして投稿してください👇\n\n{d['text']}"


# --- 表示用 ----------------------------------------------------------

def _fmt_num(n):
    if n is None:
        return "-"
    return f"{n / 10000:.1f}万" if n >= 10000 else f"{n:,}"


def _ranking_lines(videos, n=5):
    lines = []
    for i, v in enumerate(videos[:n], 1):
        outlier = f" / 登録者の{v['outlier_ratio']}倍" if v.get("outlier_ratio") else ""
        lines.append(
            f"{i}. {v['title'][:40]}\n"
            f"   {_fmt_num(v['views'])}回・{_fmt_num(v['views_per_hour'])}回/時・反応率{v['engagement_rate']}%{outlier}\n"
            f"   {v['url']}"
        )
    return "\n".join(lines)


def _format_report(topic, videos, r):
    parts = [f"📊 {topic} の分析結果", "", "【傾向】", r["summary"], "", "【バズの型】"]
    for p in r["patterns"]:
        parts.append(f"■ {p['name']}\n{p['explanation']}")
    parts += ["", "【バズ度 上位】", _ranking_lines(videos, 3), ""]
    parts.append(f"投稿案{len(r['post_drafts'])}本・企画案{len(r['video_ideas'])}本を作りました。")
    parts.append("「投稿案」「企画」で確認できます。")
    return "\n".join(parts)


def _format_ranking(user_id):
    rep = store.get_report(user_id)
    if not rep:
        return "まだ分析していません。「バズ分析」と送ってください。"
    return f"🏆 {rep['topic']}\n\n" + _ranking_lines(rep["videos"], 10)


def _format_drafts(user_id):
    drafts = store.get_drafts(user_id)
    if not drafts:
        return "投稿案がありません。先に「バズ分析」をしてください。"
    mark = {"pending": "", "approved": "✅承認済 ", "posted": "📤投稿済 ", "rejected": "❌却下 "}
    out = ["📝 投稿案（「承認 番号」で投稿）", ""]
    for i, d in enumerate(drafts, 1):
        out.append(f"【{i}】{mark.get(d.get('status'), '')}{d['platform']}\n{d['text']}\n")
    return "\n".join(out)


def _format_ideas(user_id):
    rep = store.get_report(user_id)
    if not rep:
        return "まだ分析していません。「バズ分析」と送ってください。"
    out = ["🎬 YouTube企画案", ""]
    for i, v in enumerate(rep["report"]["video_ideas"], 1):
        out.append(
            f"【{i}】{v['title']}（{v['format']}）\n"
            f"サムネ: {v['thumbnail_text']}\n"
            f"冒頭3秒: {v['hook_first_3_sec']}\n"
            + "\n".join(f"・{o}" for o in v["outline"]) + "\n"
        )
    return "\n".join(out)

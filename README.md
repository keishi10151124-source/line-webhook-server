# LINE バズ分析アシスタント

LINE公式アカウントに話しかけるだけで、次のことができます。

1. **YouTubeでバズっている動画を分析**（急上昇・キーワード・Shorts）
2. **バズの理由と型をAI（Claude）がまとめる**
3. **SNS投稿案とYouTube企画案を作る**（登録した事業内容に合わせる）
4. **LINEで承認すると投稿**（Xは自動投稿、Instagram・Threadsなどはコピー用の文を送る）

もとからある「ユーザーIDを記録する機能」もそのまま使えます。

## LINEで送るコマンド

| 送る文字 | できること |
|---|---|
| `ヘルプ` | 使い方を表示 |
| `事業 大阪の整体院。30〜50代の腰痛の人向け` | 事業情報を登録（投稿案に反映） |
| `バズ分析` | YouTube急上昇（日本）を分析 |
| `バズ分析 腰痛 ストレッチ` | 直近7日のキーワード動画を分析 |
| `ショート 腰痛` | Shortsだけを分析 |
| `ランキング` | バズ度の上位10本 |
| `投稿案` | SNS投稿案の一覧 |
| `企画` | YouTube企画案（タイトル・サムネ文字・冒頭3秒・構成） |
| `承認 1` / `却下 1` | 投稿案を承認して投稿／却下 |

## バズ度の計算

- **1時間あたりの再生数**: 公開からの再生数 ÷ 経過時間
- **反応率**: (高評価 + コメント) ÷ 再生数
- **登録者比**: 再生数 ÷ チャンネル登録者数（小さいチャンネルなのに伸びた動画ほど「型」が強い）

この3つを掛け合わせて順位をつけ、上位をClaudeに分析させます。

## 必要なキー（Render の Environment に設定）

| 環境変数 | 取得先 | 必須 |
|---|---|---|
| `LINE_CHANNEL_SECRET` | LINE Developers → チャネル基本設定 | ○ |
| `LINE_CHANNEL_ACCESS_TOKEN` | LINE Developers → Messaging API設定 | ○ |
| `YOUTUBE_API_KEY` | Google Cloud Console → YouTube Data API v3 を有効化 → 認証情報 | ○ |
| `ANTHROPIC_API_KEY` | Claude Console（platform.claude.com） | ○ |
| `X_API_KEY` `X_API_SECRET` `X_ACCESS_TOKEN` `X_ACCESS_SECRET` | X Developer Portal（投稿には有料プラン） | Xへ自動投稿する場合のみ |
| `DATA_DIR` | 保存先フォルダ。Render の Persistent Disk を使う場合に指定 | 任意 |

YouTube APIの無料枠は1日10,000ユニットです。キーワード分析は1回約100ユニット、急上昇の分析は数ユニットです。

## APIエンドポイント

| エンドポイント | メソッド | 説明 |
|--------------|---------|------|
| `/` | GET | サーバー状態確認 |
| `/webhook` | POST | LINE Webhook（署名を確認） |
| `/buzz/ranking?q=キーワード` | GET | AIを使わずバズ度ランキングだけ返す（`&shorts=1` でShortsのみ） |
| `/users` | GET | 全ユーザー一覧 |
| `/users/<user_id>` | GET | 特定ユーザー情報 |
| `/search?name=xxx` | GET | 名前でユーザー検索 |

## デプロイ（Render）

1. Renderで「New +」→「Blueprint」を選び、このリポジトリを接続（`render.yaml` を読み込みます）
2. 上の環境変数を入力
3. LINE Developers の Webhook URL に `https://<アプリ名>.onrender.com/webhook` を設定し、Webhookをオンにする

注意: Renderの無料プランは再起動するとファイルが消えます。分析結果や投稿案を残すには Persistent Disk を付けて `DATA_DIR` をそこに向けてください。

## テスト

```bash
pip install -r requirements.txt pytest
python -m pytest tests
```

## ライセンス

MIT

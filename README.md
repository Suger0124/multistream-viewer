# MultiStream Viewer

YouTube Live・Twitch の複数配信を 1 つの軽量ウィンドウで同時視聴し、**公式 API のみ**でリアルタイム弾幕コメント（横流し）を表示できる Windows 向けデスクトップアプリです。

普段使いのブラウザ（拡張機能・大量タブ）とは分離された軽量プロセスで動作し、非公式 API やスクレイピングを一切使わないクリーンな設計になっています。

---

## v1.0.1 の変更点

- 通常の上書き更新では、同じ Windows ユーザー・保存先の YouTube キーと Twitch 連携を引き継ぎます。全ウィンドウを閉じてアプリの終了を待ってから更新してください。
- YouTube のコメントをオフにすると、その枠のチャット取得を停止します。同一配信を別窓で表示している場合は、コメントが必要な窓の受信を維持します。再度オンにすると自動で受信を再開します。
- 終了済み配信のチャット取得を停止し、チャット待機中は再確認間隔を最長5分まで延ばします。動画情報は短時間再利用し、検索結果や URL からの追加直後に重複取得しません。
- 「API連携」に、このアプリでの当日の検索回数とその他の推定使用量を別々に表示します。[既定の割当](https://developers.google.com/youtube/data/determine_quota_cost) は検索100回、その他10,000 units です。太平洋時間の午前0時にリセットします。旧版の合算値は分離できないため、更新後の計測から表示します。Google 側の利用枠は更新でリセットされません。
- API キーやトークンを暗号化できない場合は、ファイルを更新せずに警告します。Twitch の認証更新が一時的に失敗しても連携情報を削除しません。サービス側で無効化された場合は再認証が必要です。

## 特徴

- **YouTube Live / Twitch の軽量複数窓視聴**
  - YouTube 動画 URL（`youtube.com/watch?v=...` / `youtu.be/...` / `youtube.com/live/...`）や Twitch の URL・チャンネル名を貼るだけで追加（スペース区切りで複数同時追加対応）。
  - **通常（自動グリッド）** / **フォーカス（メイン 1 ＋サブ列）** の 2 モード切替、各配信の**別窓ポップアウト**、**プリセット保存**、左上の **「メニュー/検索」** から **履歴/ブックマーク**（Twitch ブックマーク・YouTube チャンネルブックマーク・YouTube 視聴履歴最大 20 件・同接順/最近順/名前順並び替え対応）・**Twitch ライブ一覧**・**Twitch / YouTube 配信検索** が利用できます。
  - 各配信の上部操作バーは**ホバー表示 / 常時表示**を切り替えられ、表示時は映像に被らないよう自動調整されます。YouTube 配信には公式 IFrame Player API を使った専用ミュート＆音量スライダーを備えています。
- **公式 API のみによる軽量リアルタイムコメント表示**
  - **Twitch**: 公式 OAuth Device Code Flow（Public Client）＋認証付き TLS IRC（`chat:read`）でコメント取得、公式 Helix API（`/streams`・`/search/channels`・`/search/categories`）でライブ一覧・検索・同接数を取得。
  - **YouTube**: BYOK（ご自身の Google Cloud 無料枠の **YouTube Data API v3 キー**）による公式 `videos.list` ＋ **gRPC ストリーミング（`liveChatMessages.streamList`）** で低遅延にコメント取得（環境により自動で従来の `liveChatMessages.list` にフォールバック・REST モードでは 10 秒・15 秒間隔を選択可能）。さらに公式 `search.list`＋`videos.list` による配信中検索、および押した時だけ 2 units で配信枠を探す省クォータな **YouTube チャンネルブックマーク**（`channels.list`＋`playlistItems.list`＋`videos.list`）も備えています。
  - `OffscreenCanvas` スプライトキャッシュ描画、**複数窓用** / **全画面・単体用** の個別字幕プロファイル、左右端フェードマスクに対応。
  - 映像視聴だけならログイン・API キー設定なしですぐ利用できます。
- **クリーンな起動・終了と安全なローカル保存**
  - Python インストール不要。ローカルの Chrome / Microsoft Edge / Brave / Vivaldi 等を自動検出し、拡張機能なしの専用ウィンドウで起動します。
  - 保存した API キー・OAuth トークンは **Windows DPAPI** で暗号化してローカルにのみ保存され、公式 API 以外へは一切送信されません。
  - すべてのビューアウィンドウを閉じると、裏側のローカル中継サーバーも数秒後に自動終了します。

---

## 使い方（Windows）

### 1. ダウンロード ＆ インストール
1. **[Windows 版インストーラー（MultiStreamViewer-Setup-v1.0.1.exe）をダウンロード](../../releases/latest/download/MultiStreamViewer-Setup-v1.0.1.exe)** して実行します（[Releases ページ](../../releases/latest) からもダウンロード可能。管理者権限不要・スタートメニューとデスクトップにショートカットが作成されます）。
   > インストーラー初回起動時のみ Windows Defender SmartScreen の警告が表示される場合があります（個人ビルドで未署名のため）。「詳細情報」→「実行」で進めてください。**インストール完了後は、2 回目以降の起動で警告は出なくなります。**

### 2. 配信を追加して視聴する
- 上部の入力欄に **YouTube の動画 URL** または **Twitch の URL / チャンネル名** を貼って **「追加」** を押します。
- 一度開いた配信は左上の **「メニュー/検索」** 内の **ブックマーク** に自動保存されるため、1 クリックで再表示できます（Twitch はブックマークとして無制限、YouTube は **YT 履歴** タブに最新 20 件を保存・個別削除も可能）。Twitch ログイン後は **TW ライブ**・**TW 検索**・同接数表示、YouTube API キー設定後は **YT 検索**・**YT チャンネルブックマーク**（押した時だけ配信枠を確認する省クォータ方式）も利用できます。

### 3. コメント連携を有効にする（任意・公式 API 連携）
右上の **「API連携」** ボタンから設定します。

- **Twitch の場合**
  1. 右上の **「API連携」** → **「Twitch でログイン」** を押します。
  2. 開いた Twitch の認証画面で **「許可」** を押すだけで、コメント表示・Twitch 配信検索・ライブ一覧・同接取得が利用できるようになります。
- **YouTube の場合**
  1. [Google Cloud Console](https://console.cloud.google.com/) に Google アカウントでログインし、新しいプロジェクトを作成します。
  2. [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) を有効化し、[認証情報](https://console.cloud.google.com/apis/credentials) の **「＋認証情報を作成」→「API キー」** で、アプリケーションの制限を **「なし」**、API の制限を **「キーを制限」→「YouTube Data API v3」** に設定して API キー（`AIza...`）を作成します。
  3. アプリ内の **「API連携」**（画面内にも同じ手順とリンクがあります）へ貼り付けて **「保存」** を押せば完了です。
  4. 通常は **リアルタイム** を推奨します。REST 受信時は10秒より15秒のほうが呼び出し回数を抑えられます。不要な枠ではコメントをオフにしてください。アプリの推定値は、チャットの受信開始・再接続や REST 取得を各5 units と仮定し、キーを切り替えた場合もこの保存先での回数を合算します。実際の使用量は [Google Cloud](https://console.cloud.google.com/apis/dashboard) で確認してください。

---

## 動作環境・データ保存先

- **対応 OS**: Windows 10 / 11（64-bit）
- **必要ブラウザ**: Google Chrome / Microsoft Edge / Brave / Vivaldi のいずれか（Windows 標準の Edge でそのまま動作します）
- **インストール先**: `%LOCALAPPDATA%\Programs\MultiStream Viewer\`（Windows の「設定 → アプリ → インストールされているアプリ」からアンインストール可能）
- **設定・認証情報の保存先**: `%LOCALAPPDATA%\MultiStreamViewer\`（アップデート時も引き継がれます）
  - 実行ファイルと同じフォルダに空のファイル `portable.txt` を置くと、同じフォルダ内の `data\` に保存するポータブルモードになります。

---

## ソースから実行・ビルドする（開発者向け）

Python 3.11 以上で、以下の依存関係をインストールしてから起動します。Windows では太平洋時間の判定に `tzdata` を使います。gRPC が利用できない場合は自動で REST モードに切り替わります。

```powershell
pip install -r requirements.txt
python src/main.py
```

Windows 上で保存・更新・使用量の回帰テストを実行するには `python -m unittest discover -s tests` を使います。テストは一時フォルダとダミーの認証情報を使用します。

アプリ本体およびインストーラーを自分でビルドする場合は、同梱の `build_exe.bat` を実行してください（`dist\MultiStreamViewer\` が生成され、Inno Setup 6 が入っていれば `dist\MultiStreamViewer-Setup-*.exe` も自動生成されます）。

```powershell
.\build_exe.bat
```

---

## 規約・プライバシー・免責事項

- 本ソフトウェアは公式埋め込みプレイヤーおよび公式 API（Twitch OAuth / Helix / IRC・YouTube Data API v3）を利用する非公式ツールであり、YouTube（Google LLC）および Twitch Interactive, Inc. とは一切関係ありません。
- YouTube API Services を利用するにあたり、利用者は [YouTube 利用規約](https://www.youtube.com/t/terms) および [Google プライバシーポリシー](https://policies.google.com/privacy) に同意するものとします。Twitch 連携時は [Twitch 利用規約](https://www.twitch.tv/p/legal/terms-of-service/) が適用されます。
- データの取り扱い・保存先・連携解除・削除手順の詳細は **[プライバシーポリシー（PRIVACY.md）](PRIVACY.md)** をご確認ください。API キー・OAuth トークンは利用者の PC 内に暗号化保存され、開発者や第三者のサーバーへ送信されることはありません。
- 本ソフトウェアの利用により生じた損害について、開発者は一切の責任を負いません。自己責任でご利用ください。

## ライセンス

[MIT License](LICENSE)

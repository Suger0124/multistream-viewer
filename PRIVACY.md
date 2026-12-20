# プライバシーポリシー（Privacy Policy）

最終更新日: 2026年12月20日

本プライバシーポリシーは、Windows 向けデスクトップアプリケーション **MultiStream Viewer**（以下「本アプリ」）における利用者データの取り扱いについて説明するものです。

本アプリは **YouTube API Services** および **Twitch API** を利用しています。本アプリを利用することにより、利用者は [YouTube 利用規約](https://www.youtube.com/t/terms) および [Twitch 利用規約](https://www.twitch.tv/p/legal/terms-of-service/) に同意したものとみなされます。また、Google によるデータの取り扱いについては [Google プライバシーポリシー](https://policies.google.com/privacy)、Twitch による取り扱いについては [Twitch プライバシー通知](https://www.twitch.tv/p/legal/privacy-notice/) をご確認ください。

---

## 1. 取得・参照するデータと利用目的

本アプリは、利用者の操作に応じて以下の公式 API と直接通信します。

### YouTube Data API v3（利用者自身の API キーによる利用）
- **参照するデータ**：動画のタイトル・チャンネル名・埋め込み可否・ライブ状態・同時視聴者数、ライブチャットメッセージ（表示名・本文・スーパーチャット等）、チャンネル登録時のチャンネル ID・アップロードプレイリスト ID・アイコン URL。
- **利用目的**：アプリ内でのライブ配信検索、チャンネルブックマークからのライブ配信確認、および視聴画面上のリアルタイムコメント表示のため。

### Twitch 公式 API / OAuth（Device Code Flow）
- **参照するデータ**：ログインした利用者の Twitch ユーザー名・表示名、最小権限スコープ（`chat:read`）によるライブチャットメッセージ、公式 Helix API による配信一覧・検索結果・ライブ状態・同時視聴者数。
- **利用目的**：アプリ内での Twitch 配信検索、ライブ一覧・同接数表示、および視聴画面上のリアルタイムコメント表示のため。

---

## 2. データの保存先と保護方法（ローカル保存のみ）

本アプリが保存するデータは、**すべて利用者の PC 内にのみ保存されます。**

- **認証情報・API キー**：`%LOCALAPPDATA%\MultiStreamViewer\credentials.json`（ポータブルモード時は実行ファイルと同階層の `data\credentials.json`）に保存されます。YouTube API キーおよび Twitch OAuth トークンは、**Windows DPAPI（`CryptProtectData`）によりログイン中の Windows ユーザー固有鍵で暗号化**されます。
- **認証情報の更新**：v1.0.1 では、旧版の非暗号化形式を検出した場合は DPAPI への移行を試みます。暗号化や書き込みに失敗した場合は既存ファイルを保護して警告します。Twitch の自動更新で新たに受け取ったトークンは、保存に失敗した場合もメモリ上で保持し、実行中に保存を再試行します。
- **YouTube 使用量の推定**：認証情報と同じフォルダの `youtube-usage.json` に、太平洋時間の日付と検索回数、その他の推定使用量のみを記録します。API キーや検索語はこのファイルには保存しません。
- **アプリ設定・ブックマーク・履歴**：画面レイアウト、コメント表示設定、プリセット、Twitch ブックマーク、YouTube チャンネルブックマーク（チャンネル ID・アップロードプレイリスト ID 等）、YouTube 視聴履歴（最大 20 件）は、アプリ専用ブラウザプロファイルのローカルストレージ（`%LOCALAPPDATA%\MultiStreamViewer\browser-profile\`）にのみ保存されます。
- ライブチャットメッセージや同接数などの配信メタデータは、メモリ上での一時表示および短時間キャッシュ（最大 120 秒）のみに利用し、永続的な蓄積・再配布は行いません。

---

## 3. 第三者提供・外部サーバーへの送信について

- **開発者サーバーへの送信なし**：本アプリには開発者が運営するバックエンドサーバーやアクセス解析・トラッキング機能（Telemetry / Analytics）は一切ありません。
- **第三者への提供なし**：利用者の API キー、OAuth トークン、ブックマーク、視聴履歴等のデータが開発者や第三者へ送信・共有・販売されることはありません。
- 外部通信は、利用者の PC から YouTube（Google LLC）および Twitch（Twitch Interactive, Inc.）の公式サーバーへ直接行われる通信のみです。

---

## 4. データの削除・連携解除手順

利用者はいつでも以下の方法で保存データおよび API 連携を削除・失効できます。

1. **Twitch 連携の解除（トークン失効＋削除）**
   - アプリ右上の **「API連携」** → **「ログアウト」** を押すと、ローカルのトークンを削除してから Twitch 公式のトークン失効エンドポイント（`/oauth2/revoke`）を呼び出します。ローカルからの削除に失敗した場合や Twitch 側の失効を確認できない場合は画面で通知します。
   - Twitch 側の [接続設定ページ](https://www.twitch.tv/settings/connections) からもいつでもアクセス許可を取り消せます。
2. **YouTube API キーの削除**
   - アプリ右上の **「API連携」** → **「削除」** を押すと、ローカルの暗号化 API キーを削除します。削除に失敗した場合は画面で通知します。
   - [Google Cloud Console（認証情報）](https://console.cloud.google.com/apis/credentials) からも API キー自体をいつでも無効化・削除できます。
3. **ブックマーク・履歴・すべてのローカルデータの完全削除**
   - ブックマークおよび YouTube 視聴履歴は、メニュー内の各項目にある `×` ボタンで個別に削除できます。
   - アプリを終了した状態で `%LOCALAPPDATA%\MultiStreamViewer\` フォルダを削除し、Windows の「設定 → アプリ → インストールされているアプリ」から本アプリをアンインストールすることで、通常版のローカルデータを消去できます。ポータブルモードでは、アプリ終了後に実行ファイルと同階層の `data` フォルダを削除してください。

---

## 5. 公式規約・ポリシーへのリンク

- [YouTube 利用規約（YouTube Terms of Service）](https://www.youtube.com/t/terms)
- [Google プライバシーポリシー（Google Privacy Policy）](https://policies.google.com/privacy)
- [Twitch 利用規約（Twitch Terms of Service）](https://www.twitch.tv/p/legal/terms-of-service/)
- [Twitch プライバシー通知（Twitch Privacy Notice）](https://www.twitch.tv/p/legal/privacy-notice/)

---

## 6. お問い合わせ

本プライバシーポリシーまたは本アプリのデータ取り扱いに関するご質問・ご連絡は、GitHub リポジトリの Issues よりお願いいたします。

- **連絡先（GitHub Issues）**：https://github.com/Suger0124/multistream-viewer/issues

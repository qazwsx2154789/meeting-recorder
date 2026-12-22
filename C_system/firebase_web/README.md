# 會議記錄器網頁（Firebase Hosting）

可以看歷次會議的摘要、決議、待辦、發言比例、發言時間軸和完整對話，也可以跨會議搜尋。
資料來自樹莓派上傳的 Firestore，已經去識別化（P1、P2…）。

## 先在電腦上看

直接用瀏覽器打開 `public/index.html`，會顯示示範資料（兩場模擬會議）。

## 部署

1. Firebase 主控台：
   - Authentication → 登入方式 → 啟用 **Google**
   - 專案設定 → 一般 → 新增「網頁應用程式」→ 複製 `firebaseConfig`
2. 打開 `public/index.html`，搜尋 `FIREBASE_CONFIG = null`，換成你複製的設定；`GROUP_ID` 要跟樹莓派 `config.json` 的 `group_id` 一樣。
3. `firestore.rules` 裡的 email 換成你們組員的 Google 帳號。
4. 在這個資料夾執行：
   ```bash
   npm install -g firebase-tools
   firebase login
   firebase use --add          # 選你們的專案
   firebase deploy --only hosting,firestore:rules
   ```
5. 打開 `https://<專案ID>.web.app`，用 Google 登入。

設好 `FIREBASE_CONFIG` 之後，`demo_docs.js` 就不會被用到，可以刪掉。

## 注意

- `firebaseConfig` 不是密碼，放在網頁裡是正常的；真正擋住別人的是 `firestore.rules` 的名單。
- 搜尋是把該群組的所有逐字稿載入瀏覽器再找，一學期幾十場會議沒問題。
- 網頁只會讀資料，不會改資料。待辦打勾在樹莓派觸控螢幕上做。

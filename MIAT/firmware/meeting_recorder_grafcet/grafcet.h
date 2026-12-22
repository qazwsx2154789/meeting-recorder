// grafcet.h — 會議發言者記錄器 ESP32 端的 GRAFCET 控制器（Controller）
// 由 GRAFCET 模型依 MIAT 高階合成規則產生：
//   步 n        → 旗標 Xn（1 = 目前啟動）
//   轉移        → if (上游步 && 條件) { 上游步 = 0; 下游步 = 1; }
//   動作        → action_xx() 裡的 if (Xn) { ... }
//   巨集步      → 進入時啟動子圖初始步，子圖最後一步成立後離開並清除子圖
//
//   G1   A1 收音與發言者判斷（主控制器）   步 10–17（步 15 為巨集步，展開為 G13）
//   G13  A13 發言者判斷                   步 130–134（選擇分支）
//   G14  A14 按鍵（去彈跳、切換錄音）       步 140–142（在另一個 FreeRTOS 工作中與 G1 並行）
//
// 這個檔只放控制邏輯與簡單運算；跟硬體有關的動作（Datapath）由外部提供：
//   hw_init()             初始化 UART、燈環、按鍵工作、兩組 I2S
//   hw_read_block()       兩組 I2S 各讀 0.1 秒，讀完回傳 1
//   hw_levels(lv)         算三支麥克風的音量 lv[3]，並轉成 16 位元錄音
//   hw_send_block(m, v)   送出上一塊聲音（UART 封包）
//   hw_show_ring(m, v)    更新燈環
//   hw_button()           讀按鍵腳位（沒按 = 1）
#pragma once
#include <stdint.h>
#include <stdbool.h>

#define VOICE_RATIO  3.0f   // 比自己的背景音大幾倍算有人說話
#define SWITCH_RATIO 1.3f   // 要比目前的人大聲這麼多倍才換人
#define SWITCH_COUNT 2      // 連續幾次（每次 0.1 秒）才換人
#define WARMUP_BLOCKS 5     // 剛上電丟掉的區塊數
#define CALIB_BLOCKS  15    // 第 6–15 塊（1 秒）量背景音

void hw_init(void);
bool hw_read_block(void);
void hw_levels(float lv[3]);
void hw_send_block(int mic, bool voice);
void hw_show_ring(int mic, bool voice);
int  hw_button(void);

// ---------- 步變數 ----------
uint8_t X10 = 1, X11, X12, X13, X14, X15, X16, X17;   // G1（X10 為初始步）
uint8_t X130, X131, X132, X133, X134;                 // G13（巨集步 15 啟動時才有效）
uint8_t X140 = 1, X141, X142;                         // G14（X140 為初始步）

// ---------- 模組之間的資料（IDEF0 的箭頭） ----------
volatile bool recording = false;   // G14 → G1：錄音中
bool init_ok = false, read_done = false;
uint32_t blocks = 0;               // 已讀的區塊數
float lv[3], quiet[3] = {0, 0, 0}; // 音量、背景音
int loud = 0, who = 0, candidate = 0, count = 0;
bool voice = false, lastVoice = false, sw = false;
int btn_v = 1, btn_last = 1, btn_same = 0;

// ================= G13：發言者判斷（巨集步 15 的子圖） =================
void grafcet_g13(void) {
  if (X130 && !sw)                       { X130 = 0; X131 = 1; }
  else if (X130 && sw)                   { X130 = 0; X132 = 1; }
  else if (X131)                         { X131 = 0; X134 = 1; }
  else if (X132 && count >= SWITCH_COUNT){ X132 = 0; X133 = 1; }
  else if (X132 && count <  SWITCH_COUNT){ X132 = 0; X134 = 1; }
  else if (X133)                         { X133 = 0; X134 = 1; }
}

void action_g13(void) {
  if (X130) sw = voice && loud != who && lv[loud] > SWITCH_RATIO * lv[who];
  if (X131) count = 0;
  if (X132) { count = (loud == candidate) ? count + 1 : 1; candidate = loud; }
  if (X133) { who = loud; count = 0; }
}

// ================= G1：主控制器 =================
void grafcet_g1(void) {
  if (X10 && init_ok)                                   { X10 = 0; X11 = 1; }
  else if (X11 && read_done)                            { X11 = 0; X12 = 1; read_done = false; }
  else if (X12 && blocks <= WARMUP_BLOCKS)              { X12 = 0; X11 = 1; }
  else if (X12 && blocks > WARMUP_BLOCKS && blocks <= CALIB_BLOCKS) { X12 = 0; X13 = 1; }
  else if (X12 && blocks > CALIB_BLOCKS)                { X12 = 0; X14 = 1; }
  else if (X13)                                         { X13 = 0; X11 = 1; }
  else if (X14)                                         { X14 = 0; X15 = 1; X130 = 1; }  // 進 G13
  else if (X15 && X134 && blocks > CALIB_BLOCKS + 1)    { X15 = 0; X134 = 0; X16 = 1; }  // 離開
  else if (X15 && X134 && blocks == CALIB_BLOCKS + 1)   { X15 = 0; X134 = 0; X17 = 1; }
  else if (X16)                                         { X16 = 0; X17 = 1; }
  else if (X17)                                         { X17 = 0; X11 = 1; }
}

void action_g1(void) {
  if (X10) { hw_init(); init_ok = true; }
  if (X11) read_done = hw_read_block();
  if (X12) { hw_levels(lv); blocks++; }
  if (X13) for (int m = 0; m < 3; m++) quiet[m] += lv[m] / 10;
  if (X14) {
    for (int m = 0; m < 3; m++)
      quiet[m] = lv[m] < quiet[m] ? 0.7f * quiet[m] + 0.3f * lv[m] : quiet[m] * 1.002f;
    loud = 0;
    for (int m = 1; m < 3; m++) if (lv[m] > lv[loud]) loud = m;
    voice = lv[loud] > VOICE_RATIO * quiet[loud];
  }
  if (X16) hw_send_block(who, lastVoice);    // 晚一塊送：換人時連前 0.1 秒一起算給新的人
  if (X17) { lastVoice = voice; hw_show_ring(who, voice); }
}

// 主迴圈每次呼叫一次 = 一次掃描（scan）。子圖先演化，主圖再演化，最後執行動作
void scan_g1(void) {
  grafcet_g13();
  grafcet_g1();
  action_g1();
  action_g13();
}

// ================= G14：按鍵（每 10 ms 掃描一次） =================
void grafcet_g14(void) {
  if (X140 && btn_same >= 3 && btn_v == 0)      { X140 = 0; X141 = 1; }   // 穩定按下
  else if (X141)                                { X141 = 0; X142 = 1; }
  else if (X142 && btn_same >= 3 && btn_v == 1) { X142 = 0; X140 = 1; }   // 穩定放開
}

void action_g14(void) {
  if (X140 || X142) {                      // 取樣：連續 3 次一樣才算數（去彈跳）
    btn_v = hw_button();
    btn_same = (btn_v == btn_last) ? btn_same + 1 : 0;
    btn_last = btn_v;
  }
  if (X141) recording = !recording;        // 切換錄音
}

void scan_g14(void) {
  grafcet_g14();
  action_g14();
}

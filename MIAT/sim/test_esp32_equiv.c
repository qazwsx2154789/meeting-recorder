// test_esp32_equiv.c — 在電腦上驗證 GRAFCET 合成的控制器與原版 loop() 行為相同
// 作法：同一組三支麥克風的音量序列，分別餵給
//   (1) 原版 meeting_recorder.ino 的 loop() 判斷邏輯（原封不動複製，只把硬體呼叫換成測試替身）
//   (2) grafcet.h 合成出的 G1 + G13 控制器
// 逐塊比對「送出的封包（座位、有人說話）」與「燈環（發言者、有人說話）」。
// 按鍵 G14 另外用含彈跳的按鍵波形，比對切換錄音的次數與時間。
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "../firmware/meeting_recorder_grafcet/grafcet.h"

#define MAXB 1200                 // 一個情境最多幾塊（120 秒）
static float scen[MAXB][3];       // 情境：每塊三支麥克風的音量
static int nblk, ri;              // 區塊數、讀到第幾塊

typedef struct { int n; int mic[MAXB]; int voice[MAXB]; } Log;
static Log sentA, ringA, sentB, ringB;
static Log *sent, *ring;
static long scans;

// ---------------- 測試替身（取代硬體 Datapath） ----------------
void hw_init(void) {}
bool hw_read_block(void) { return ri < nblk; }
void hw_levels(float o[3]) { memcpy(o, scen[ri++], sizeof(float) * 3); }
void hw_send_block(int mic, bool v) { sent->mic[sent->n] = mic; sent->voice[sent->n++] = v; }
void hw_show_ring(int mic, bool v) { ring->mic[ring->n] = mic; ring->voice[ring->n++] = v; }
static int pin_now = 1;
int hw_button(void) { return pin_now; }

// ---------------- (1) 原版 loop() 的判斷邏輯 ----------------
static void orig_run(void) {
  uint32_t blocks = 0;
  float quiet[3] = {0, 0, 0};
  int who = 0, candidate = 0, count = 0;
  bool lastVoice = false;
  for (ri = 0; ri < nblk;) {
    float lv[3];
    hw_levels(lv);                               // = level(m)、toPcm(m)
    blocks++;
    if (blocks <= 5) continue;
    if (blocks <= 15) { for (int m = 0; m < 3; m++) quiet[m] += lv[m] / 10; continue; }
    for (int m = 0; m < 3; m++)
      quiet[m] = lv[m] < quiet[m] ? 0.7f * quiet[m] + 0.3f * lv[m] : quiet[m] * 1.002f;
    int loud = 0;
    for (int m = 1; m < 3; m++) if (lv[m] > lv[loud]) loud = m;
    bool voice = lv[loud] > 3.0f * quiet[loud];
    if (voice && loud != who && lv[loud] > 1.3f * lv[who]) {
      count = (loud == candidate) ? count + 1 : 1;
      candidate = loud;
      if (count >= 2) { who = loud; count = 0; }
    } else {
      count = 0;
    }
    if (blocks > 16) hw_send_block(who, lastVoice);
    lastVoice = voice;
    hw_show_ring(who, voice);
  }
}

// ---------------- (2) GRAFCET 合成版 ----------------
static void reset_grafcet(void) {
  X10 = 1; X11 = X12 = X13 = X14 = X15 = X16 = X17 = 0;
  X130 = X131 = X132 = X133 = X134 = 0;
  init_ok = read_done = false; blocks = 0;
  quiet[0] = quiet[1] = quiet[2] = 0;
  loud = who = candidate = count = 0; voice = lastVoice = sw = false;
}

static void grafcet_run(void) {
  reset_grafcet();
  ri = 0; scans = 0;
  // 讀完最後一塊、回到步 11 且已經沒有資料時停止
  while (!(X11 && ri >= nblk)) {
    scan_g1();
    scans++;
  }
}

// ---------------- 產生情境 ----------------
static unsigned rng_state;
static float frand(void) { rng_state = rng_state * 1664525u + 1013904223u; return (rng_state >> 8) / 16777216.0f; }

// 三種情境：輪流發言、兩人搶話、咳嗽和短暫雜音
static void make_scenario(int kind) {
  nblk = 300 + (int)(frand() * 900);
  float bg[3] = {20 + frand() * 40, 20 + frand() * 40, 20 + frand() * 40};
  int speaker = -1, left = 0;
  for (int t = 0; t < nblk; t++) {
    if (left-- <= 0) { speaker = (frand() < 0.25f) ? -1 : (int)(frand() * 3); left = 3 + (int)(frand() * 40); }
    for (int m = 0; m < 3; m++) scen[t][m] = bg[m] * (0.7f + 0.6f * frand());
    if (t >= 16 && speaker >= 0) {
      float s = 200 + frand() * 800;
      scen[t][speaker] += s;
      for (int m = 0; m < 3; m++) if (m != speaker) scen[t][m] += s * (0.2f + 0.3f * frand());   // 隔壁麥克風也收得到
      if (kind == 1 && frand() < 0.3f) scen[t][(speaker + 1) % 3] += s * (0.8f + 0.6f * frand()); // 搶話
    }
    if (kind == 2 && frand() < 0.05f) scen[t][(int)(frand() * 3)] += 1500 * frand();             // 咳嗽、碰撞
  }
}

static int same_log(Log *a, Log *b) {
  if (a->n != b->n) return 0;
  for (int i = 0; i < a->n; i++) if (a->mic[i] != b->mic[i] || a->voice[i] != b->voice[i]) return 0;
  return 1;
}

// ---------------- 按鍵 G14 ----------------
// 產生 1 ms 解析度的按鍵波形：按下與放開時各有一段 0–8 ms 的彈跳
static int wave[200000], wlen;
static void make_button_wave(int presses) {
  wlen = 0;
  for (int p = 0; p < presses; p++) {
    int idle = 300 + (int)(frand() * 2000), hold = 80 + (int)(frand() * 600);
    for (int i = 0; i < idle; i++) wave[wlen++] = 1;
    int b = (int)(frand() * 8);
    for (int i = 0; i < b; i++) wave[wlen++] = frand() < 0.5f;
    for (int i = 0; i < hold; i++) wave[wlen++] = 0;
    b = (int)(frand() * 8);
    for (int i = 0; i < b; i++) wave[wlen++] = frand() < 0.5f;
  }
  for (int i = 0; i < 500; i++) wave[wlen++] = 1;
}

static int orig_button(int *times) {     // 原版 buttonTask
  int stable = 1, same = 0, last = 1, n = 0;
  bool rec = false;
  for (int t = 0; t < wlen; t += 10) {
    int v = wave[t];
    same = (v == last) ? same + 1 : 0;
    last = v;
    if (same >= 3 && v != stable) { stable = v; if (v == 0) { rec = !rec; times[n++] = t; } }
  }
  return n;
}

static int grafcet_button(int *times) {  // G14
  X140 = 1; X141 = X142 = 0; btn_v = 1; btn_last = 1; btn_same = 0; recording = false;
  int n = 0;
  for (int t = 0; t < wlen; t += 10) {
    pin_now = wave[t];
    bool before = recording;
    scan_g14();
    if (recording != before) times[n++] = t;
  }
  return n;
}

int main(void) {
  int ok = 0, total = 0, blocks_total = 0, switches = 0;
  long scan_total = 0;
  const char *kind_name[] = {"輪流發言", "兩人搶話", "咳嗽雜音"};
  int kind_ok[3] = {0}, kind_n[3] = {0};
  rng_state = 20261229u;
  for (int i = 0; i < 300; i++) {
    int kind = i % 3;
    make_scenario(kind);
    memset(&sentA, 0, sizeof sentA); memset(&ringA, 0, sizeof ringA);
    memset(&sentB, 0, sizeof sentB); memset(&ringB, 0, sizeof ringB);
    sent = &sentA; ring = &ringA; orig_run();
    sent = &sentB; ring = &ringB; grafcet_run();
    int same = same_log(&sentA, &sentB) && same_log(&ringA, &ringB);
    ok += same; total++; kind_ok[kind] += same; kind_n[kind]++;
    blocks_total += nblk; scan_total += scans;
    for (int k = 1; k < ringA.n; k++) switches += ringA.mic[k] != ringA.mic[k - 1];
  }
  printf("【G1 + G13 發言者判斷】原版 loop() 與 GRAFCET 合成版逐塊比對\n");
  for (int k = 0; k < 3; k++) printf("  %s：%d/%d 個情境完全相同\n", kind_name[k], kind_ok[k], kind_n[k]);
  printf("  合計 %d/%d 個情境、%d 塊（%.1f 分鐘），發言者切換 %d 次，封包與燈環輸出完全相同\n",
         ok, total, blocks_total, blocks_total / 600.0, switches);
  printf("  平均每塊（0.1 秒）掃描 %.2f 次\n\n", (double)scan_total / blocks_total);

  // Token 追蹤：找出第一次換人的那一塊，重跑並印出那一塊每次掃描後的啟動步
  rng_state = 7u; make_scenario(0);
  sent = &sentB; ring = &ringB; memset(&sentB, 0, sizeof sentB); memset(&ringB, 0, sizeof ringB);
  reset_grafcet(); ri = 0; scans = 0;
  int prev_who = 0, target = -1, from = 0, to = 0;
  while (!(X11 && ri >= nblk) && target < 0) {
    scan_g1(); scans++;
    if (X17) { if (who != prev_who) { target = ri; from = prev_who; to = who; } prev_who = who; }
  }
  printf("【Token 追蹤】第 %d 塊換人（麥克風 %d → 麥克風 %d），這一塊每次掃描後的啟動步：\n", target, from + 1, to + 1);
  memset(&sentB, 0, sizeof sentB); memset(&ringB, 0, sizeof ringB);
  reset_grafcet(); ri = 0; scans = 0;
  while (!(X11 && ri == target - 1)) { scan_g1(); scans++; }
  long base = scans;
  do {
    scan_g1(); scans++;
    printf("  掃描 %ld：{", scans - base);
    static const char *nm[] = {"10","11","12","13","14","15","16","17","130","131","132","133","134"};
    uint8_t *xs[] = {&X10,&X11,&X12,&X13,&X14,&X15,&X16,&X17,&X130,&X131,&X132,&X133,&X134};
    int first = 1;
    for (int i = 0; i < 13; i++) if (*xs[i]) { printf(first ? "%s" : ", %s", nm[i]); first = 0; }
    printf("}  count=%d who=%d\n", count, who + 1);
  } while (!X11);

  // 按鍵
  int ta[2000], tb[2000], bok = 0, presses = 0, maxdelay = 0, cnt = 0;
  for (int i = 0; i < 100; i++) {
    int p = 5 + (int)(frand() * 10);
    make_button_wave(p);
    int na = orig_button(ta), nb = grafcet_button(tb);
    presses += p; cnt += na;
    int same = (na == nb);
    for (int k = 0; same && k < na; k++) { int d = tb[k] - ta[k]; if (d < 0 || d > 10) same = 0; if (d > maxdelay) maxdelay = d; }
    bok += same;
  }
  printf("\n【G14 按鍵】含 0–8 ms 彈跳的按鍵波形 100 組、共 %d 次按壓\n", presses);
  printf("  原版切換 %d 次；%d/100 組切換次數相同，GRAFCET 版每次切換最多晚 %d ms\n", cnt, bok, maxdelay);
  return (ok == total && bok == 100) ? 0 : 1;
}

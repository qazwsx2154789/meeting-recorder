// 步驟 3：WS2812 燈環 + 按鍵模組
// 燈環：V->5V  G->GND  DI->330Ω->GPIO17
// 按鍵：S->GPIO12  +->3V3（不可接 5V）  -->GND
// 結果：燈一顆一顆繞圈；每按一次按鍵，綠色和紅色互換
// 開機時不要按著按鍵（程式會把開機時的狀態當成「沒按」）

const int PIN_RING = 17;
const int PIN_BUTTON = 12;
const int LEDS = 12;
const int BRIGHT = 30;           // 0~255，不要調太亮

rmt_obj_t *rmt = NULL;
rmt_data_t bits[LEDS * 24];
uint8_t color[LEDS][3];          // 紅、綠、藍

void showRing() {
  int k = 0;
  const int order[3] = {1, 0, 2};  // WS2812 的傳送順序是 綠、紅、藍
  for (int n = 0; n < LEDS; n++)
    for (int c = 0; c < 3; c++)
      for (int b = 7; b >= 0; b--) {
        bool one = color[n][order[c]] & (1 << b);
        bits[k].level0 = 1;
        bits[k].duration0 = one ? 8 : 4;  // 單位 0.1 微秒
        bits[k].level1 = 0;
        bits[k].duration1 = one ? 4 : 8;
        k++;
      }
  rmtWriteBlocking(rmt, bits, LEDS * 24);
}

int idleLevel;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BUTTON, INPUT);    // 模組上已有電阻
  delay(100);
  idleLevel = digitalRead(PIN_BUTTON);
  rmt = rmtInit(PIN_RING, RMT_TX_MODE, RMT_MEM_64);
  if (rmt == NULL) Serial.println("RMT init failed");
  else rmtSetTick(rmt, 100);     // 100 ns
  Serial.printf("button idle level = %d\n", idleLevel);
}

void loop() {
  static int pos = 0;
  static bool red = false, last = false;
  static uint32_t tMove = 0, tChange = 0;

  bool pressed = digitalRead(PIN_BUTTON) != idleLevel;
  if (pressed != last && millis() - tChange > 30) {  // 去彈跳
    tChange = millis();
    last = pressed;
    if (pressed) {
      red = !red;
      Serial.println("button pressed");
    }
  }

  if (rmt != NULL && millis() - tMove > 200) {
    tMove = millis();
    memset(color, 0, sizeof(color));
    color[pos][red ? 0 : 1] = BRIGHT;
    showRing();
    pos = (pos + 1) % LEDS;
  }
}

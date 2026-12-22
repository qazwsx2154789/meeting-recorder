// 會議發言者記錄器：ESP32-S3 韌體（A 部分）
// 三支 INMP441 麥克風、一人一支；每 0.1 秒比較音量，最大聲的那支就是發言者
// 按一下按鍵開始錄音，再按一下結束
// 燈環：待機 = 一顆藍燈；錄音中沒人講話 = 一顆白燈；有人講話 = 那個人的 4 顆燈（1 紅、2 綠、3 黃）
// 每 0.1 秒經 UART（921600 baud）送一包二進位資料給樹莓派：
//   A5 5A 'M' 'R' | seq u32 | angle u16 | flags u8 | mic u8 | 1600 個 int16 聲音 | 檢查碼 u16
//   flags：第 0 位元 = 有人說話，第 1 位元 = 錄音中
// angle 是座位代號（30、150、270），對應 B 的座位設定，不是量出來的聲音方向
#include <driver/i2s.h>
#include <soc/gpio_sig_map.h>
#include <soc/io_mux_reg.h>
#include <esp_rom_gpio.h>

const int SEAT_ANGLE[3] = {30, 150, 270};  // 麥克風 1 小明、2 小華、3 阿傑
const int PIN_RING = 17, PIN_BUTTON = 12, LEDS = 12;
const int FS = 16000;             // 取樣率，B 要 16 kHz
const int N = 1600;               // 0.1 秒
const float VOICE_RATIO = 3.0;    // 比自己的背景音大幾倍算有人說話
const float SWITCH_RATIO = 1.3;   // 要比目前的人大聲這麼多倍才換人
const int SWITCH_COUNT = 2;       // 連續幾次（每次 0.1 秒）才換人

const float GAIN[3] = {4, 4, 6};  // 錄音放大倍數（三支分開調）

int32_t rawA[N * 2], rawB[N * 2];
int16_t pcm[2][3][N];             // 這一塊和上一塊的聲音

struct __attribute__((packed)) Packet {
  uint8_t magic[4];
  uint32_t seq;
  uint16_t angle;
  uint8_t voice, mic;
  int16_t audio[N];
  uint16_t sum;
} pkt;

void installPort(i2s_port_t port, bool master, int sck, int ws, int sd) {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)((master ? I2S_MODE_MASTER : I2S_MODE_SLAVE) | I2S_MODE_RX);
  cfg.sample_rate = FS;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 512;
  ESP_ERROR_CHECK(i2s_driver_install(port, &cfg, 0, NULL));
  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = sck;
  pins.ws_io_num = ws;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = sd;
  ESP_ERROR_CHECK(i2s_set_pin(port, &pins));
}

void drain(i2s_port_t port) {
  size_t got;
  do { got = 0; i2s_read(port, rawA, sizeof(rawA), &got, 0); } while (got > 0);
}

// 音量：先濾掉約 200 Hz 以下的低頻（冷氣、手摩擦），再算均方根
float level(int m) {
  static float x1[3], y1[3], x2[3], y2[3];
  const float a = 0.927f;
  int32_t *src = (m < 2) ? rawA : rawB;
  int ch = m % 2;
  float sq = 0;
  for (int i = 0; i < N; i++) {
    float x = src[i * 2 + ch] >> 8;
    float y = a * (y1[m] + x - x1[m]);
    x1[m] = x; y1[m] = y;
    float z = a * (y2[m] + y - x2[m]);
    x2[m] = y; y2[m] = z;
    sq += z * z;
  }
  return sqrtf(sq / N);
}

rmt_obj_t *rmt = NULL;
rmt_data_t bits[LEDS * 24];
volatile bool recording = false;

void setLed(int n, int r, int g, int b) {
  uint32_t v = (uint32_t)g << 16 | (uint32_t)r << 8 | b;   // WS2812 順序：綠、紅、藍
  for (int i = 0; i < 24; i++) {
    bool one = v >> (23 - i) & 1;
    rmt_data_t &d = bits[n * 24 + i];
    d.level0 = 1; d.duration0 = one ? 8 : 4;               // 單位 0.1 微秒
    d.level1 = 0; d.duration1 = one ? 4 : 8;
  }
}

void showRing(int mic, bool voice) {
  const int color[3][3] = {{30, 0, 0}, {0, 30, 0}, {25, 15, 0}};  // 1 紅、2 綠、3 黃
  for (int n = 0; n < LEDS; n++) {
    if (recording && voice && n / 4 == mic) setLed(n, color[mic][0], color[mic][1], color[mic][2]);
    else if (recording && !voice && n == 0) setLed(n, 8, 8, 8);
    else if (!recording && n == 0) setLed(n, 0, 0, 15);
    else setLed(n, 0, 0, 0);
  }
  if (rmt) rmtWriteBlocking(rmt, bits, LEDS * 24);
}

// 每 10 ms 看一次按鍵，連續 3 次一樣才算數（去彈跳）；沒按時是 1
void buttonTask(void *) {
  int stable = 1, same = 0, last = 1;
  for (;;) {
    int v = digitalRead(PIN_BUTTON);
    same = (v == last) ? same + 1 : 0;
    last = v;
    if (same >= 3 && v != stable) {
      stable = v;
      if (v == 0) recording = !recording;
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

// 轉成 16 位元錄音：濾掉約 80 Hz 以下、放大、超過上限就截斷
void toPcm(int m, int16_t *out) {
  static float x1[3], y1[3];
  int32_t *src = (m < 2) ? rawA : rawB;
  int ch = m % 2;
  for (int i = 0; i < N; i++) {
    float x = src[i * 2 + ch] / 65536.0f;
    float y = 0.9695f * (y1[m] + x - x1[m]);
    x1[m] = x; y1[m] = y;
    out[i] = (int16_t)constrain(y * GAIN[m], -32767.0f, 32767.0f);
  }
}

// 送出一塊；換人時用前 20 ms 淡入淡出，避免「啪」一聲
void sendBlock(int16_t block[3][N], int mic, bool voice) {
  static uint32_t seq = 0;
  static int lastMic = 0;
  memcpy(pkt.magic, "\xA5\x5AMR", 4);
  pkt.seq = seq++;
  pkt.angle = SEAT_ANGLE[mic];
  pkt.voice = (voice ? 1 : 0) | (recording ? 2 : 0);
  pkt.mic = mic + 1;
  memcpy(pkt.audio, block[mic], sizeof(pkt.audio));
  if (mic != lastMic)
    for (int i = 0; i < 320; i++)
      pkt.audio[i] = (block[lastMic][i] * (320 - i) + block[mic][i] * i) / 320;
  lastMic = mic;
  uint16_t s = 0;
  const uint8_t *b = (const uint8_t *)&pkt;
  for (size_t i = 0; i < sizeof(pkt) - 2; i++) s = (s << 1 | s >> 15) ^ b[i];
  pkt.sum = s;
  Serial.write(b, sizeof(pkt));
}

void setup() {
  Serial.setTxBufferSize(8192);
  Serial.begin(921600);
  pinMode(PIN_BUTTON, INPUT);
  rmt = rmtInit(PIN_RING, RMT_TX_MODE, RMT_MEM_64);
  if (rmt) rmtSetTick(rmt, 100);
  showRing(0, false);
  xTaskCreate(buttonTask, "button", 2048, NULL, 2, NULL);
  installPort(I2S_NUM_1, false, 15, 16, 7);  // 麥克風 3
  installPort(I2S_NUM_0, true, 4, 5, 6);     // 麥克風 1、2
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[4]);     // 時脈在晶片內部接給 I2S1
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[5]);
  esp_rom_gpio_connect_in_signal(4, I2S1I_BCK_IN_IDX, false);
  esp_rom_gpio_connect_in_signal(5, I2S1I_WS_IN_IDX, false);
  i2s_stop(I2S_NUM_0);
  i2s_stop(I2S_NUM_1);
  drain(I2S_NUM_0);
  drain(I2S_NUM_1);
  i2s_start(I2S_NUM_1);
  i2s_start(I2S_NUM_0);
}

void loop() {
  static uint32_t blocks = 0;
  static float quiet[3] = {0, 0, 0};
  static int who = 0, candidate = 0, count = 0;
  size_t got = 0;
  i2s_read(I2S_NUM_0, rawA, sizeof(rawA), &got, portMAX_DELAY);
  i2s_read(I2S_NUM_1, rawB, sizeof(rawB), &got, portMAX_DELAY);
  float lv[3];
  static int cur = 0;
  static bool lastVoice = false;
  cur ^= 1;
  for (int m = 0; m < 3; m++) { lv[m] = level(m); toPcm(m, pcm[cur][m]); }
  blocks++;
  if (blocks <= 5) return;                   // 剛上電的資料不穩
  if (blocks <= 15) {                        // 1 秒量背景音，這時不要講話
    for (int m = 0; m < 3; m++) quiet[m] += lv[m] / 10;
    return;
  }
  for (int m = 0; m < 3; m++)
    quiet[m] = lv[m] < quiet[m] ? 0.7f * quiet[m] + 0.3f * lv[m] : quiet[m] * 1.002f;

  int loud = 0;
  for (int m = 1; m < 3; m++) if (lv[m] > lv[loud]) loud = m;
  bool voice = lv[loud] > VOICE_RATIO * quiet[loud];
  if (voice && loud != who && lv[loud] > SWITCH_RATIO * lv[who]) {
    count = (loud == candidate) ? count + 1 : 1;
    candidate = loud;
    if (count >= SWITCH_COUNT) { who = loud; count = 0; }
  } else {
    count = 0;
  }
  // 晚一塊送：確定換人時，連前 0.1 秒一起算給新的人
  if (blocks > 16) sendBlock(pcm[cur ^ 1], who, lastVoice);
  lastVoice = voice;
  showRing(who, voice);
}
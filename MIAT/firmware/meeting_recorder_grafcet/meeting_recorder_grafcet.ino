// 會議發言者記錄器：ESP32-S3 韌體（GRAFCET 高階合成版）
// 控制器（Controller）在 grafcet.h，由 GRAFCET 模型 G1、G13、G14 合成；
// 這個檔只放跟硬體有關的動作（Datapath / Driver），沿用原版 meeting_recorder.ino 的函式。
// 封包格式、燈環、按鍵行為都跟原版相同：
//   A5 5A 'M' 'R' | seq u32 | angle u16 | flags u8 | mic u8 | 1600 個 int16 聲音 | 檢查碼 u16
#include <driver/i2s.h>
#include <soc/gpio_sig_map.h>
#include <soc/io_mux_reg.h>
#include <esp_rom_gpio.h>
#include "grafcet.h"

const int SEAT_ANGLE[3] = {30, 150, 270};  // 麥克風 1、2、3 的座位代號
const int PIN_RING = 17, PIN_BUTTON = 12, LEDS = 12;
const int FS = 16000;             // 取樣率 16 kHz
const int N = 1600;               // 一塊 = 0.1 秒
const float GAIN[3] = {4, 4, 6};  // 錄音放大倍數

int32_t rawA[N * 2], rawB[N * 2];
int16_t pcm[2][3][N];             // 這一塊和上一塊的聲音
int cur = 0;

struct __attribute__((packed)) Packet {
  uint8_t magic[4];
  uint32_t seq;
  uint16_t angle;
  uint8_t voice, mic;
  int16_t audio[N];
  uint16_t sum;
} pkt;

// ---------------- Driver：I2S ----------------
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

// ---------------- Datapath：音量與錄音 ----------------
// 音量：先濾掉約 200 Hz 以下的低頻，再算均方根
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

// ---------------- Driver：燈環 ----------------
rmt_obj_t *rmt = NULL;
rmt_data_t bits[LEDS * 24];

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

// ---------------- Driver：UART 封包 ----------------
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

// ---------------- 給控制器呼叫的動作 ----------------
// G14 在自己的 FreeRTOS 工作裡每 10 ms 掃描一次，與 G1 並行
void buttonTask(void *) {
  for (;;) {
    scan_g14();
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

void hw_init(void) {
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

bool hw_read_block(void) {
  size_t got = 0;
  i2s_read(I2S_NUM_0, rawA, sizeof(rawA), &got, portMAX_DELAY);
  i2s_read(I2S_NUM_1, rawB, sizeof(rawB), &got, portMAX_DELAY);
  return true;
}

void hw_levels(float out[3]) {
  cur ^= 1;
  for (int m = 0; m < 3; m++) { out[m] = level(m); toPcm(m, pcm[cur][m]); }
}

void hw_send_block(int mic, bool v) { sendBlock(pcm[cur ^ 1], mic, v); }
void hw_show_ring(int mic, bool v) { showRing(mic, v); }
int hw_button(void) { return digitalRead(PIN_BUTTON); }

// ---------------- 系統程式 ----------------
void setup() {}            // 初始化在 G1 的初始步 10 執行

void loop() {
  scan_g1();               // 一次掃描：轉移 → 動作
}

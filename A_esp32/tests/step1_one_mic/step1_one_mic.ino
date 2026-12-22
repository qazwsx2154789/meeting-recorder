// 步驟 1：單顆 INMP441 測試（每一顆都用這個程式測一次）
// 接線：VDD->3V3  GND->GND  SCK->GPIO4  WS->GPIO5  SD->GPIO6  L/R->GND
// 看結果：工具 -> 序列繪圖家，115200
//   L/R 接 GND 時看 left；L/R 接 3V3 時看 right
#include <driver/i2s.h>

const int SAMPLE_RATE = 48000;   // 每秒取樣 48000 次
const int PIN_SCK = 4;
const int PIN_WS  = 5;
const int PIN_SD  = 6;
const int FRAMES  = 480;         // 一次讀 480 組左右聲道 = 10 ms

int32_t buf[FRAMES * 2];

void setup() {
  Serial.begin(115200);

  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = SAMPLE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 256;
  ESP_ERROR_CHECK(i2s_driver_install(I2S_NUM_0, &cfg, 0, NULL));

  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = PIN_SCK;
  pins.ws_io_num = PIN_WS;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = PIN_SD;
  ESP_ERROR_CHECK(i2s_set_pin(I2S_NUM_0, &pins));

  delay(500);  // 麥克風剛上電的資料不穩
}

// 音量：先扣掉平均值（直流偏移），再算均方根
float level(int ch) {
  double sum = 0, sq = 0;
  for (int i = 0; i < FRAMES; i++) sum += buf[i * 2 + ch] >> 8;  // 只有高 24 位元有效
  double mean = sum / FRAMES;
  for (int i = 0; i < FRAMES; i++) {
    double v = (buf[i * 2 + ch] >> 8) - mean;
    sq += v * v;
  }
  return sqrt(sq / FRAMES);
}

void loop() {
  static float maxL = 0, maxR = 0;
  static int n = 0;
  size_t got = 0;
  i2s_read(I2S_NUM_0, buf, sizeof(buf), &got, portMAX_DELAY);
  if (got != sizeof(buf)) return;

  maxL = max(maxL, level(0));
  maxR = max(maxR, level(1));
  if (++n == 5) {  // 每 50 ms 印一次
    Serial.printf("left:%.0f,right:%.0f\n", maxL, maxR);
    maxL = maxR = 0;
    n = 0;
  }
}

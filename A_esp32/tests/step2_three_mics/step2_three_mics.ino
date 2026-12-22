// 步驟 2：三顆麥克風 + 拍手同步測試
// SCK 排：GPIO4、三顆 SCK      WS 排：GPIO5、三顆 WS（GPIO15、16 不用接線）
// SD-A 排：GPIO6、麥克風 1、2 的 SD     SD-B 排：GPIO7、麥克風 3 的 SD
// L/R：麥克風 1、3 接 GND；麥克風 2 接 3V3
// 看結果：工具 -> 序列埠監控視窗，115200
#include <driver/i2s.h>
#include <soc/gpio_sig_map.h>
#include <soc/io_mux_reg.h>
#include <esp_rom_gpio.h>

const int SAMPLE_RATE = 48000;
const int N = 1024;              // 一塊 1024 個樣本，約 21 ms
const int MAX_LAG = 60;          // 最多找前後 60 個樣本
const float CLAP_RATIO = 8.0;    // 峰值超過平常音量幾倍算拍手；太敏感就調大

int32_t rawA[N * 2], rawB[N * 2];
float hist[3][N * 2];            // 每顆麥克風保留前一塊 + 這一塊

void installPort(i2s_port_t port, bool master, int sck, int ws, int sd) {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)((master ? I2S_MODE_MASTER : I2S_MODE_SLAVE) | I2S_MODE_RX);
  cfg.sample_rate = SAMPLE_RATE;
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

// 把停止前殘留的舊資料讀光，兩組才會從同一刻開始
void drain(i2s_port_t port) {
  size_t got;
  do {
    got = 0;
    i2s_read(port, rawA, sizeof(rawA), &got, 0);
  } while (got > 0);
}

void setup() {
  Serial.begin(115200);
  installPort(I2S_NUM_1, false, 15, 16, 7);  // 從屬：麥克風 3
  installPort(I2S_NUM_0, true, 4, 5, 6);     // 主控：麥克風 1、2，產生時脈
  // 在晶片內部把 GPIO4/5 的時脈接給 I2S1，不用外部跳線
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[4]);
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[5]);
  esp_rom_gpio_connect_in_signal(4, I2S1I_BCK_IN_IDX, false);
  esp_rom_gpio_connect_in_signal(5, I2S1I_WS_IN_IDX, false);
  i2s_stop(I2S_NUM_0);
  i2s_stop(I2S_NUM_1);
  drain(I2S_NUM_0);
  drain(I2S_NUM_1);
  i2s_start(I2S_NUM_1);  // 從屬先啟動，等時脈
  i2s_start(I2S_NUM_0);  // 主控啟動，時脈一出來兩組一起收
  Serial.println("ready");
}

bool readBlock() {
  size_t a = 0, b = 0;
  i2s_read(I2S_NUM_0, rawA, sizeof(rawA), &a, pdMS_TO_TICKS(500));
  i2s_read(I2S_NUM_1, rawB, sizeof(rawB), &b, pdMS_TO_TICKS(500));
  if (a != sizeof(rawA) || b != sizeof(rawB)) {
    Serial.printf("no data: I2S0=%u I2S1=%u bytes \n",
                  (unsigned)a, (unsigned)b);
    return false;
  }
  for (int m = 0; m < 3; m++) {
    memmove(hist[m], hist[m] + N, N * sizeof(float));
    int32_t *src = (m < 2) ? rawA : rawB;
    int ch = m % 2;
    double sum = 0;
    for (int i = 0; i < N; i++) sum += src[i * 2 + ch] >> 8;
    float mean = sum / N;
    for (int i = 0; i < N; i++) hist[m][N + i] = (src[i * 2 + ch] >> 8) - mean;
  }
  return true;
}

float rmsOf(int m) {
  float s = 0;
  for (int i = N; i < 2 * N; i++) s += hist[m][i] * hist[m][i];
  return sqrtf(s / N);
}

// 麥克風 m 比麥克風 1 晚幾個樣本收到（負數 = 比較早）
int lagTo1(int m, int start, int len, float *score) {
  float best = -2;
  int bestLag = 0;
  for (int lag = -MAX_LAG; lag <= MAX_LAG; lag++) {
    float xy = 0, xx = 1, yy = 1;
    for (int i = 0; i < len; i++) {
      float x = hist[0][start + i], y = hist[m][start + i + lag];
      xy += x * y;
      xx += x * x;
      yy += y * y;
    }
    float r = xy / sqrtf(xx * yy);
    if (r > best) { best = r; bestLag = lag; }
  }
  *score = best;
  return bestLag;
}

void loop() {
  static float quiet = 0;
  static int warmup = 0, hold = 0, tick = 0;

  if (!readBlock()) return;
  if (warmup < 40) {  // 前 0.8 秒只用來量平常音量
    warmup++;
    if (warmup > 20) quiet = (quiet == 0) ? rmsOf(0) : 0.9f * quiet + 0.1f * rmsOf(0);
    return;
  }

  if (++tick >= 24) {  // 約每 0.5 秒印一次音量
    tick = 0;
    Serial.printf("level  m1=%.0f  m2=%.0f  m3=%.0f\n",
                  rmsOf(0), rmsOf(1), rmsOf(2));
  }
  if (hold > 0) { hold--; return; }

  // 找緩衝區中段的最大峰值，前後都有足夠資料可以比對
  int pk = N / 2;
  for (int i = N / 2; i < N + N / 2; i++)
    if (fabsf(hist[0][i]) > fabsf(hist[0][pk])) pk = i;
  if (fabsf(hist[0][pk]) > CLAP_RATIO * quiet && fabsf(hist[0][pk]) > 20000) {
    int start = pk - 100, len = 300;
    float s2, s3;
    int d2 = lagTo1(1, start, len, &s2);
    int d3 = lagTo1(2, start, len, &s3);
    Serial.printf("CLAP   d2=%d (%.2f)  d3=%d (%.2f)\n", d2, s2, d3, s3);
    hold = 24;  // 0.5 秒內不重複觸發，避開回音
  } else {
    quiet = 0.98f * quiet + 0.02f * rmsOf(0);
  }
}

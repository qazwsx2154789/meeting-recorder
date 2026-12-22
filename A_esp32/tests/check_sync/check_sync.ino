// 檢查同步：把麥克風 1 的資料同時送進 I2S0 和 I2S1，量兩組差幾個樣本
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
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[6]);
  esp_rom_gpio_connect_in_signal(6, I2S1I_SD_IN_IDX, false);
  i2s_stop(I2S_NUM_0);
  i2s_stop(I2S_NUM_1);
  drain(I2S_NUM_0);
  drain(I2S_NUM_1);
  i2s_start(I2S_NUM_1);  // 從屬先啟動，等時脈
  i2s_start(I2S_NUM_0);  // 主控啟動，時脈一出來兩組一起收
  Serial.println("ready");
}

void loop() {
  static int block = 0;
  size_t a = 0, b = 0;
  i2s_read(I2S_NUM_0, rawA, sizeof(rawA), &a, pdMS_TO_TICKS(500));
  i2s_read(I2S_NUM_1, rawB, sizeof(rawB), &b, pdMS_TO_TICKS(500));
  if (++block < 40 || block % 12) return;   // 約每 0.25 秒比一次
  int best = 0, bestLag = 9999;
  for (int lag = -300; lag <= 300; lag++) {
    int same = 0;
    for (int i = 312; i < 712; i++)
      same += (rawA[i * 2] >> 8) == (rawB[(i + lag) * 2] >> 8);
    if (same > best) { best = same; bestLag = lag; }
  }
  Serial.printf("SYNC offset=%d match=%d/400 a=%u b=%u\n", bestLag, best, (unsigned)a, (unsigned)b);
}
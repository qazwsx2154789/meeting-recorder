// 步驟 4：一人一支麥克風，判斷誰在說話
// 每 0.1 秒輸出：秒數,角度,有沒有人說話,三支的音量
// 角度是「座位代表值」，不是量出來的方向，對應 B 的座位設定
#include <driver/i2s.h>
#include <soc/gpio_sig_map.h>
#include <soc/io_mux_reg.h>
#include <esp_rom_gpio.h>

const int SEAT_ANGLE[3] = {30, 150, 270};  // 麥克風 1 小明、2 小華、3 阿傑
const int FS = 16000;             // 取樣率，B 要 16 kHz
const int N = 1600;               // 0.1 秒
const float VOICE_RATIO = 3.0;    // 比自己的背景音大幾倍算有人說話
const float SWITCH_RATIO = 1.3;   // 要比目前的人大聲這麼多倍才換人
const int SWITCH_COUNT = 2;       // 連續幾次（每次 0.1 秒）才換人

int32_t rawA[N * 2], rawB[N * 2];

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

void setup() {
  Serial.begin(115200);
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
  Serial.println("time_sec,angle_deg,voice,m1,m2,m3");
}

void loop() {
  static uint32_t blocks = 0;
  static float quiet[3] = {0, 0, 0};
  static int who = 0, candidate = 0, count = 0;
  size_t got = 0;
  i2s_read(I2S_NUM_0, rawA, sizeof(rawA), &got, portMAX_DELAY);
  i2s_read(I2S_NUM_1, rawB, sizeof(rawB), &got, portMAX_DELAY);
  float lv[3];
  for (int m = 0; m < 3; m++) lv[m] = level(m);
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
  Serial.printf("%.1f,%d,%d,%.0f,%.0f,%.0f\n", blocks * 0.1f, SEAT_ANGLE[who], voice, lv[0], lv[1], lv[2]);
}
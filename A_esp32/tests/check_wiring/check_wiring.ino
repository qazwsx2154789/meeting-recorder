// 檢查接線：看時脈有沒有從 GPIO4/5 傳到 GPIO15/16，以及第三顆的資料線
#include <driver/i2s.h>
#include <soc/gpio_sig_map.h>
#include <soc/io_mux_reg.h>
#include <esp_rom_gpio.h>

int32_t buf[1024];

void installPort(i2s_port_t port, bool master, int sck, int ws, int sd) {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)((master ? I2S_MODE_MASTER : I2S_MODE_SLAVE) | I2S_MODE_RX);
  cfg.sample_rate = 48000;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 256;
  Serial.printf("install %d: %d\n", port, i2s_driver_install(port, &cfg, 0, NULL));
  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = sck;
  pins.ws_io_num = ws;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = sd;
  Serial.printf("pins %d: %d\n", port, i2s_set_pin(port, &pins));
}

// 一條接好的線：不管內部上拉或下拉，都會跟著時脈跳動，而且和來源一致
void compare(const char *name, int src, int dst) {
  for (int up = 0; up < 2; up++) {
    pinMode(dst, up ? INPUT_PULLUP : INPUT_PULLDOWN);
    PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[src]);
    delay(5);
    int same = 0, hs = 0, hd = 0;
    for (int i = 0; i < 20000; i++) {
      uint32_t v = REG_READ(GPIO_IN_REG);
      int a = (v >> src) & 1, b = (v >> dst) & 1;
      same += a == b; hs += a; hd += b;
    }
    Serial.printf("%s GPIO%d->GPIO%d pull%s: same=%d%% src_high=%d%% dst_high=%d%%\n",
                  name, src, dst, up ? "up" : "down", same / 200, hs / 200, hd / 200);
  }
}

void readPort(const char *name, i2s_port_t port) {
  size_t total = 0;
  int nz[2] = {0, 0};
  int32_t lo[2] = {INT32_MAX, INT32_MAX}, hi[2] = {INT32_MIN, INT32_MIN};
  for (int k = 0; k < 30; k++) {
    size_t got = 0;
    i2s_read(port, buf, sizeof(buf), &got, pdMS_TO_TICKS(50));
    total += got;
    if (k < 10) continue;
    for (size_t i = 0; i < got / 4; i++) {
      int32_t v = buf[i] >> 8;
      nz[i & 1] += v != 0;
      lo[i & 1] = min(lo[i & 1], v);
      hi[i & 1] = max(hi[i & 1], v);
    }
  }
  Serial.printf("%s: bytes=%u left nonzero=%d range=%d..%d | right nonzero=%d range=%d..%d\n",
                name, (unsigned)total, nz[0], lo[0], hi[0], nz[1], lo[1], hi[1]);
}

void setup() {
  Serial.begin(115200);
  installPort(I2S_NUM_0, true, 4, 5, 6);
  delay(300);
}

void loop() {
  Serial.println("---- check");
  compare("SCK", 4, 15);
  compare("WS ", 5, 16);
  readPort("I2S0", I2S_NUM_0);
  installPort(I2S_NUM_1, false, 15, 16, 7);
  readPort("I2S1 via wires 15/16", I2S_NUM_1);
  // 不靠 15/16 的線，在晶片內部直接把 GPIO4/5 的時脈接給 I2S1
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[4]);
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[5]);
  esp_rom_gpio_connect_in_signal(4, I2S1I_BCK_IN_IDX, false);
  esp_rom_gpio_connect_in_signal(5, I2S1I_WS_IN_IDX, false);
  readPort("I2S1 via internal 4/5", I2S_NUM_1);
  i2s_driver_uninstall(I2S_NUM_1);
  delay(1000);
}
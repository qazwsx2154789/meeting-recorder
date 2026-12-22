// 步驟 0：板上 RGB 燈測試（不用接任何東西）
// 課本第 11 章：ESP32-S3-WROOM-1 用 38，ESP32-S3-MINI-1 用 48
const int LED_PIN = 38;   // 不亮就改成 48 再上傳一次

void setup() {
  Serial.begin(115200);
}

void loop() {
  neopixelWrite(LED_PIN, 30, 0, 0);  // 紅
  Serial.println("on");
  delay(500);
  neopixelWrite(LED_PIN, 0, 0, 0);   // 滅
  Serial.println("off");
  delay(500);
}

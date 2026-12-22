// 檢查按鍵：按下時，看哪一支腳的電位有變
const int PINS[] = {1, 2, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 21, 38, 39, 40, 41, 42, 47, 48, 3, 46, 45, 0};
const int COUNT = sizeof(PINS) / sizeof(PINS[0]);
int last[COUNT];
void setup() {
  Serial.begin(115200);
  delay(200);
  pinMode(12, INPUT_PULLDOWN); delay(20); int d = digitalRead(12);
  pinMode(12, INPUT_PULLUP);   delay(20); int u = digitalRead(12);
  Serial.printf("GPIO12 pulldown=%d pullup=%d (%s)\n", d, u, d == u ? "connected" : "FLOATING, nothing connected");
  for (int i = 0; i < COUNT; i++) { pinMode(PINS[i], INPUT_PULLUP); }
  delay(20);
  for (int i = 0; i < COUNT; i++) last[i] = digitalRead(PINS[i]);
  Serial.print("low at start:");
  for (int i = 0; i < COUNT; i++) if (!last[i]) Serial.printf(" %d", PINS[i]);
  Serial.println();
}
void loop() {
  for (int i = 0; i < COUNT; i++) {
    int v = digitalRead(PINS[i]);
    if (v != last[i]) { last[i] = v; Serial.printf("CHANGE GPIO%d -> %d at %lu ms\n", PINS[i], v, millis()); }
  }
  delay(15);
}
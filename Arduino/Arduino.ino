#include <AccelStepper.h>
#include <string.h>

// 핀 번호 : Nano 는 D2 / D5 / D8, ESP32-S3 는 GPIO2 / GPIO5 / GPIO8 (같은 번호에 옮겨 꽂는다)
#define DIR_PIN 2
#define STEP_PIN 5
#define ENA_PIN 8
const long LEFT_POS = 0;
const long RIGHT_POS = 3250;
const float SPEEDS[] = {500, 900, 1300};
const float ACCEL = 500;
const unsigned long WATCHDOG_MS = 2000;
AccelStepper stepper(AccelStepper::DRIVER, STEP_PIN, DIR_PIN);

enum Mode { IDLE, RUNNING, RETURNING, STOPPING };
Mode mode = IDLE;
bool calibrated = false;
int level = 1;
unsigned long lastPing = 0;
char buffer[48];
uint8_t used = 0;
bool overflow = false;

void error(const char *msg) { Serial.print(F("ERROR,")); Serial.println(msg); }
void finishStop() {
  mode = IDLE;
  Serial.println(F("STOPPED"));
}
void abortMotion() {
  calibrated = false;
  if (mode == STOPPING) return;
  if (!stepper.isRunning()) { finishStop(); return; }
  stepper.stop();
  // Keep the commanded braking target inside the configured travel range.
  if (stepper.targetPosition() > RIGHT_POS) stepper.moveTo(RIGHT_POS);
  if (stepper.targetPosition() < LEFT_POS) stepper.moveTo(LEFT_POS);
  mode = STOPPING;
  Serial.println(F("STOPPING"));
}
void setLevel(int n) {
  level = n;
  stepper.setMaxSpeed(SPEEDS[n-1]);
  Serial.print(F("LEVEL,")); Serial.println(level);
}
void homeDone() {
  mode = IDLE;
  Serial.println(F("HOME_DONE"));
}
void startMotion(int n) {
  if (mode != IDLE || stepper.isRunning()) { error("BUSY"); return; }
  if (!calibrated || stepper.currentPosition() != LEFT_POS) { error("SET_ZERO_FIRST"); return; }
  setLevel(n);
  lastPing = millis();
  mode = RUNNING;
  stepper.moveTo(RIGHT_POS);
  Serial.println(F("CONVEYOR START"));
}
void handle(const char *cmd) {
  if (!strcmp(cmd, "PING")) { lastPing = millis(); Serial.println(F("PONG")); }
  else if (!strcmp(cmd, "ZERO")) {
    if (mode != IDLE || stepper.isRunning()) { error("BUSY"); return; }
    // Operator must physically align basket to HOME before sending ZERO.
    stepper.setCurrentPosition(LEFT_POS);
    calibrated = true;
    Serial.println(F("ZERO_OK"));
  } else if (!strcmp(cmd, "START")) startMotion(level);
  else if (strlen(cmd)==7 && !strncmp(cmd,"START,",6) && cmd[6]>='1' && cmd[6]<='3') startMotion(cmd[6]-'0');
  else if (strlen(cmd)==1 && cmd[0]>='1' && cmd[0]<='3') {
    if (mode != IDLE) { error("BUSY"); return; }
    setLevel(cmd[0]-'0');
  } else if (!strcmp(cmd, "RETURN")) {
    if (!calibrated) { error("SET_ZERO_FIRST"); return; }
    if (mode == STOPPING) { error("BUSY"); return; }
    if (mode == IDLE && stepper.currentPosition() == LEFT_POS) { homeDone(); return; }
    if (mode != RUNNING && mode != RETURNING) { error("NOT_RUNNING"); return; }
    mode = RETURNING;  // Keep current target and speed; stop only at HOME.
    Serial.println(F("RETURNING"));
  } else if (!strcmp(cmd,"STOP")) abortMotion();
  else if (!strcmp(cmd,"WIN")) {
    // WIN is the same as RETURN, not an abrupt stop.
    handle("RETURN");
  } else if (!strcmp(cmd,"POS")) {
    Serial.print(F("POSITION:")); Serial.println(stepper.currentPosition());
  } else if (!strcmp(cmd,"EN0") || !strcmp(cmd,"EN1")) {
    if (mode != IDLE || stepper.isRunning()) { error("BUSY"); return; }
    digitalWrite(ENA_PIN, cmd[2]=='1' ? HIGH : LOW);
    calibrated = false;
    Serial.println(F("ENA_CHANGED"));
  } else error("UNKNOWN_COMMAND");
}
void setup() {
  Serial.begin(115200);
#if defined(ARDUINO_ARCH_ESP32) && ARDUINO_USB_CDC_ON_BOOT
  Serial.setTxTimeoutMs(1);   // USB 직결 : PC 가 읽지 않아도 모터 펄스가 밀리지 않게
#endif
  pinMode(ENA_PIN, OUTPUT);
  digitalWrite(ENA_PIN, LOW); // Same as existing known configuration.
  stepper.setMaxSpeed(SPEEDS[0]);
  stepper.setAcceleration(ACCEL);
  stepper.setMinPulseWidth(10);
  stepper.setCurrentPosition(LEFT_POS);
  Serial.println(F("CONVEYOR READY"));
}
void loop() {
  // Limit serial processing per iteration to keep stepper.run() responsive.
  for (uint8_t i=0; i<24 && Serial.available(); ++i) {
    char c=Serial.read();
    if (c=='\n') {
      if (overflow) error("LINE_TOO_LONG");
      else if (used) { buffer[used]='\0'; handle(buffer); }
      used=0; overflow=false;
    } else if (c!='\r') {
      if (used<sizeof(buffer)-1 && !overflow) buffer[used++]=c;
      else overflow=true;
    }
  }
  if ((mode==RUNNING || mode==RETURNING) && millis()-lastPing>WATCHDOG_MS) {
    Serial.println(F("ERROR,WATCHDOG"));
    abortMotion();
  }
  if (stepper.distanceToGo()==0 && !stepper.isRunning()) {
    if (mode==STOPPING) finishStop();
    else if (mode==RUNNING || mode==RETURNING) {
      if (stepper.currentPosition()==LEFT_POS) {
        if (mode==RETURNING) homeDone();
        else stepper.moveTo(RIGHT_POS);
      } else if (stepper.currentPosition()==RIGHT_POS) stepper.moveTo(LEFT_POS);
      else { error("INVALID_POSITION"); abortMotion(); }
    }
  }
  stepper.run();
}

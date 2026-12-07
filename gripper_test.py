# =========================================================
# 그리퍼 단독 시험  (DART Studio 에서 실행. 로봇팔은 움직이지 않는다)
#
#   GRIP 때 컨트롤러 오류가 나는 원인이 그리퍼 / 배선인지 확인한다.
#   1) SWITCH_WAIT = 2.0  (수업 Quiz_5 와 같은 방식)
#   2) 문제가 없으면 SWITCH_WAIT = 0.05  (dart_studio.py 의 GRIPPER_SWITCH_WAIT)
# =========================================================
SWITCH_WAIT = 2.0
REPEAT = 5


def switch(output):
    set_tool_digital_output(-1)
    set_tool_digital_output(-2)
    wait(SWITCH_WAIT)
    set_tool_digital_output(output)
    wait(2.0)


for i in range(REPEAT):
    tp_log("CLOSE " + str(i + 1) + "  SWITCH_WAIT=" + str(SWITCH_WAIT))
    switch(1)
    tp_log("OPEN " + str(i + 1))
    switch(2)

tp_log("GRIPPER TEST END")

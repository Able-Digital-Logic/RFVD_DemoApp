import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from demo.ui_logic import MenuLogic, SCREEN_NAME
m = MenuLogic()
n = 0
for line in open(sys.argv[1]):
    p = line.split()
    if not p:
        continue
    if p[0] == "B":
        m.button(p[1]); a = p[1]
    else:
        m.tap(int(p[1]), int(p[2])); a = "tap %s,%s" % (p[1], p[2])
    n += 1
    print("%2d %-14s screen=%-8s focus=%d dialog=%d display=%d carrier=%d scanner=%d msg=%s" % (
        n, a, SCREEN_NAME[m.screen], m.focus, int(m.dialog), int(m.display_on), m.carrier, int(m.scanner), m.msg))

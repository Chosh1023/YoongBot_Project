"""Bench test with live heartbeat. No robot required. Close Arduino Serial Monitor first.
Run: python conveyor_test.py COM4
Commands: ZERO, START,1, START,2, START,3, RETURN, STOP, POS, QUIT
ZERO only when the basket is physically aligned at HOME and both machines are stopped.
"""
import queue
import sys
import threading
import time
import serial

def main():
    commands=queue.Queue()
    def read_input():
        while True:
            try: cmd=input('> ').strip().upper()
            except EOFError: cmd='QUIT'
            commands.put(cmd)
            if cmd=='QUIT': return
    with serial.Serial(sys.argv[1] if len(sys.argv)>1 else 'COM4',115200,timeout=0.05,write_timeout=0.2) as port:
        time.sleep(2.5)
        port.reset_input_buffer()
        print('ZERO / START,1 / START,2 / START,3 / RETURN / STOP / POS / QUIT')
        print('No basket/load for first motion test. Align physical HOME before ZERO.')
        threading.Thread(target=read_input,daemon=True).start()
        last_ping=0.0; last_pong=time.monotonic(); buf=bytearray()
        try:
            while True:
                now=time.monotonic()
                if now-last_ping>=0.4:
                    port.write(b'PING\n'); last_ping=now
                if now-last_pong>2.5: raise RuntimeError('Arduino heartbeat timeout')
                buf.extend(port.read(max(1,min(port.in_waiting,4096))))
                while b'\n' in buf:
                    line,_,rest=buf.partition(b'\n'); buf=bytearray(rest)
                    text=line.decode(errors='replace').strip()
                    if text=='PONG': last_pong=now
                    else: print('Arduino:',text)
                try: cmd=commands.get_nowait()
                except queue.Empty: continue
                if cmd=='QUIT': break
                if cmd: port.write((cmd+'\n').encode('ascii'))
        finally:
            try: port.write(b'STOP\n')
            except serial.SerialException: pass
if __name__=='__main__': main()

"""Passive, timestamped driver/status capture. This class never sends CAN frames."""
from __future__ import annotations
import json,threading,time
from pathlib import Path

class PassiveFeedbackRecorder:
    def __init__(self,channel:str,path:Path):
        self.channel=channel;self.path=path;self.stop=threading.Event();self.error=None;self.thread=None;self.bus=None
    def open(self):
        import can
        ids=[0x2a1]+list(range(0x261,0x267))
        self.bus=can.interface.Bus(channel=self.channel,interface='socketcan',receive_own_messages=False,
            can_filters=[{'can_id':i,'can_mask':0x7ff,'extended':False} for i in ids])
        self.path.parent.mkdir(parents=True,exist_ok=True)
        def worker():
            try:
                with self.path.open('w') as out:
                    while not self.stop.is_set():
                        msg=self.bus.recv(timeout=.1)
                        if msg is None:continue
                        out.write(json.dumps({'timestamp':msg.timestamp,'received_at':time.time(),
                            'can_id':hex(msg.arbitration_id),'data_hex':msg.data.hex()})+'\n')
            except Exception as exc:self.error=str(exc)
        self.thread=threading.Thread(target=worker,daemon=True);self.thread.start()
    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(timeout=2)
        if self.bus:self.bus.shutdown()

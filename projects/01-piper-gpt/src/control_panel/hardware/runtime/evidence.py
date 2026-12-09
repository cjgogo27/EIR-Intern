"""Continuous camera recorder, with original passive CAN recorder kept intact."""
import pathlib,threading,time,json,cv2
class VideoEvidence:
    def __init__(self,cameras,output):
        self.cameras=cameras;self.out=pathlib.Path(output);self.out.mkdir(parents=True,exist_ok=True);self.stop=threading.Event();self.errors=[];self.counts={k:0 for k in cameras};self.threads=[]
    def open(self):
        for role,camera in self.cameras.items():
            def worker(role=role,camera=camera):
                writer=cv2.VideoWriter(str(self.out/(role+'.mp4')),cv2.VideoWriter_fourcc(*'mp4v'),5,(640,480));seq=None
                try:
                    if not writer.isOpened():raise RuntimeError('Video writer unavailable')
                    with (self.out/(role+'_timestamps.jsonl')).open('w') as f:
                        while not self.stop.is_set():
                            frame,stamp,seq=camera.read_rgbd(require_new_since=seq,timeout_s=2);frame.validate();writer.write(frame.color);self.counts[role]+=1;f.write(json.dumps({'frame':self.counts[role],'source_arrival_unix':stamp,'camera_sequence':seq,'written_unix':time.time()})+'\n');f.flush();self.stop.wait(.2)
                except Exception as e:self.errors.append(role+': '+str(e))
                finally:writer.release()
            t=threading.Thread(target=worker,daemon=True);t.start();self.threads.append(t)
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            self.check()
            if min(self.counts.values())>=3:return
            time.sleep(.1)
        raise RuntimeError('Evidence recording did not become ready')
    def check(self):
        if self.errors:raise RuntimeError('Evidence recorder: '+str(self.errors))
    def close(self):
        self.stop.set()
        for t in self.threads:t.join(timeout=3)
        (self.out/'recording_summary.json').write_text(json.dumps({'counts':self.counts,'errors':self.errors,'fps_container':5,'timing':'actual acquisition stamps in sidecars; constant-rate container is approximate'},indent=2))

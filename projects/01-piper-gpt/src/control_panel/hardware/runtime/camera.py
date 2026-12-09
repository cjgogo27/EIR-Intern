"""Fresh stationary RGB-D observations; preserve raw samples, never fill holes."""
import pathlib,sys,os,time,json
import numpy as np

class Camera:
    def __init__(self,config,output):
        self.config=config;self.out=pathlib.Path(output);self.out.mkdir(parents=True,exist_ok=True);self.count=0
        sys.path.insert(0,config['preparation_root']);os.environ['ORBBEC_SDK_ROOT']=config['sdk_library']
        from guava_real.camera.orbbec_camera import RGBDCamera
        self.camera=RGBDCamera('top',config['top_camera_uid_prefix'])
        self.wrist=RGBDCamera('wrist',config['wrist_camera_uid_prefix']);self.video=None

    def open(self):
        self.camera.open(timeout_s=12);self.wrist.open(timeout_s=12);time.sleep(1)
        from evidence import VideoEvidence
        self.video=VideoEvidence({'top':self.camera,'wrist':self.wrist},self.out/'videos');self.video.open()

    def close(self):
        if self.video:self.video.close()
        self.camera.close();self.wrist.close()

    def capture_settled(self):
        samples=[];seq=self.camera.seq();self.count+=1
        for i in range(7):
            f,stamp,seq=self.camera.read_rgbd(require_new_since=seq,timeout_s=2);f.validate();samples.append((f,stamp,seq))
            np.save(self.out/f'capture_{self.count:03d}_raw_{i}_depth_m.npy',f.meters())
        depth=np.stack([x[0].meters() for x in samples]);valid=np.isfinite(depth).sum(0)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',RuntimeWarning);fused=np.nanmedian(depth,axis=0)
        fused[valid<4]=np.nan;f,stamp,seq=samples[-1];i=f.metadata['sdk_post_d2c_camera_parameters']['depthIntrinsic'];K=[[i['fx'],0,i['cx']],[0,i['fy'],i['cy']],[0,0,1]]
        metadata={**f.metadata,'temporal_fusion':'7 stationary frames, per-pixel median, at least4 valid samples, no hole filling','raw_sequences':[x[2] for x in samples],'raw_arrival_stamps':[x[1] for x in samples]}
        return {'bgr':f.color,'depth_m':fused,'K':K,'metadata':metadata,'timestamp':stamp}

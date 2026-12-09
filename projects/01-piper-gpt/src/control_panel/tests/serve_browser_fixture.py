"""UI-only fixture: no CAN, cameras, GPU, paid API or real adapter."""
import pathlib,sys,tempfile,os,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]));from test_panel import Adapter
from manager import Manager
from server import create_server
os.environ['GUAVA_API_KEY']='fixture-only-never-used-for-network';temp=tempfile.TemporaryDirectory();adapter=Adapter();manager=Manager(pathlib.Path(__file__).resolve().parents[1]/'catalog.json',pathlib.Path(temp.name)/'runs',adapter);server=create_server('127.0.0.1',18734,manager)
print(json.dumps({'fixture':'no hardware or API','port':18734}),flush=True)
try:server.serve_forever(poll_interval=.2)
finally:server.server_close();temp.cleanup()

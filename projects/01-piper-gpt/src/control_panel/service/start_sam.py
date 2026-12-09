import torch
torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.cuda.set_per_process_memory_fraction(0.40,0)
from guava.scripts.sam3_server import main
main(device='cuda',port=18219,host='127.0.0.1')

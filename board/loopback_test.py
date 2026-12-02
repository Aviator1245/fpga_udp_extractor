import numpy as np
from pynq import Overlay, allocate

# Step 3: program the FPGA with our design (+ read eth_dma.hwh)
ol = Overlay('/home/xilinx/eth_dma/eth_dma.bit')
dma = ol.axi_dma_0

# Step 4: two DMA-able buffers in DDR (physically contiguous)
N = 64
tx = allocate(shape=(N,), dtype=np.uint8)   # goes to the FPGA
rx = allocate(shape=(N,), dtype=np.uint8)   # FPGA output lands here
tx[:] = np.arange(N, dtype=np.uint8)        # known pattern 0..63
rx[:] = 0

print("tx phys addr:", hex(tx.physical_address))
print("rx phys addr:", hex(rx.physical_address))

# Step 5: start the transfers
# arm the receive side first, so the FIFO's output always has somewhere to go
dma.recvchannel.transfer(rx)   # S2MM: "write whatever comes back to rx"
dma.sendchannel.transfer(tx)   # MM2S: "read N bytes from tx and stream them out"

# Step 6: wait until both are done (polling the DMA status registers)
dma.sendchannel.wait()
dma.recvchannel.wait()

# Step 7: check
print("rx[:16]:", rx[:16])
print("match:", np.array_equal(tx, rx))

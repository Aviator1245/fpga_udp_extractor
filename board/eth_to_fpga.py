import socket
import numpy as np
from pynq import Overlay, allocate

# 1. load the FPGA design and get the DMA
ol  = Overlay('/home/xilinx/eth_dma/eth_dma.bit')
dma = ol.axi_dma_0

# 2. two DMA buffers, big enough for any normal frame
tx = allocate(shape=(2048,), dtype=np.uint8)
rx = allocate(shape=(2048,), dtype=np.uint8)

# 3. raw socket: whole Ethernet frames from eth0
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
s.bind(("eth0", 0))

def is_test_packet(f):
    """IPv4 + UDP + dst port 5000, so SSH and other traffic is ignored."""
    if len(f) < 42 or f[12:14] != b"\x08\x00" or f[23] != 0x11:
        return False
    u = 14 + (f[14] & 0x0F) * 4
    return int.from_bytes(f[u+2:u+4], "big") == 5000

def expected_payload(f):
    """What udp_payload_extract should output: bytes 42 .. 14 + IP total length - 1."""
    ip_total = int.from_bytes(f[16:18], "big")
    return f[42:14 + ip_total]

print("waiting for UDP packets to port 5000 (Ctrl+C to stop)...")
while True:
    f = s.recv(2048)
    if not is_test_packet(f):
        continue
    n = len(f)
    exp = expected_payload(f)
    if len(exp) == 0:
        print("skipping empty-payload packet (the FPGA would output nothing and the DMA would wait forever)")
        continue

    # 4. copy the frame into the DMA buffer
    tx[:n] = np.frombuffer(f, dtype=np.uint8)

    # 5. send it through the FPGA
    dma.recvchannel.transfer(rx)
    dma.sendchannel.transfer(tx, nbytes=n)
    dma.sendchannel.wait()
    dma.recvchannel.wait()

    # 6. what came back should be just the UDP payload
    m = dma.recvchannel.transferred
    out = bytes(rx[:m])
    print(f"in {n} bytes, out {m} bytes, payload match: {out == exp}, out: {out}")

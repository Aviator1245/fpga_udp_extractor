"""
cocotb testbench for udp_payload_extract.v

Builds Ethernet frames with Scapy, streams them into s_axis (with optional random
tvalid gaps), collects m_axis (with optional random tready stalls), and compares
against a Python reference model of the spec.

Run:  make            (Icarus)
      make WAVES=1    (also dumps a waveform you can open in GTKWave/Surfer)
"""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge, with_timeout
from scapy.all import ARP, ICMP, IP, UDP, Ether, Raw

MAC_DST = "02:00:00:00:00:02"
MAC_SRC = "02:00:00:00:00:01"
IP_SRC, IP_DST = "10.0.0.1", "10.0.0.2"


# --------------------------------------------------------------------------- frames
def pad60(b: bytes) -> bytes:
    """Real NICs pad short frames to 60 bytes (FCS already stripped). Scapy doesn't."""
    return b.ljust(60, b"\x00")


def udp_frame(payload: bytes, dport=5000, **ip_kw) -> bytes:
    pkt = Ether(dst=MAC_DST, src=MAC_SRC) / IP(src=IP_SRC, dst=IP_DST, **ip_kw) \
        / UDP(sport=53873, dport=dport) / Raw(payload)
    return pad60(bytes(pkt))


def arp_frame() -> bytes:
    return pad60(bytes(Ether(dst="ff:ff:ff:ff:ff:ff", src=MAC_SRC) / ARP(pdst=IP_DST)))


def icmp_frame() -> bytes:
    return pad60(bytes(Ether(dst=MAC_DST, src=MAC_SRC) / IP(src=IP_SRC, dst=IP_DST) / ICMP() / b"ping"))


def random_payload(n: int) -> bytes:
    return bytes(random.getrandbits(8) for _ in range(n))


# --------------------------------------------------------------------------- reference model
def expected_output(f: bytes):
    """What the spec says the DUT must output for frame f (None = nothing)."""
    if len(f) < 43:                           # need at least byte 42 to output anything
        return None
    if f[12:14] != b"\x08\x00":               # EtherType IPv4
        return None
    if f[14] != 0x45:                         # IPv4, IHL = 5
        return None
    if (int.from_bytes(f[20:22], "big") & 0x3FFF) != 0:   # MF bit or fragment offset
        return None
    if f[23] != 0x11:                         # UDP
        return None
    total_len = int.from_bytes(f[16:18], "big")
    if total_len < 29:                        # no payload
        return None
    payload_end = 14 + total_len              # exclusive
    out = f[42:min(payload_end, len(f))]      # truncated frame -> whatever arrived
    return out or None


# --------------------------------------------------------------------------- driver / monitor
async def reset(dut):
    dut.aresetn.value = 0
    dut.s_axis_tvalid.value = 0
    dut.s_axis_tdata.value = 0
    dut.s_axis_tlast.value = 0
    dut.m_axis_tready.value = 0
    await ClockCycles(dut.aclk, 5)
    dut.aresetn.value = 1
    await RisingEdge(dut.aclk)


async def drive(dut, frames, p_gap=0.0):
    """AXI-Stream source. Once tvalid is high it stays high (same data) until accepted."""
    for f in frames:
        i = 0
        holding = False
        while i < len(f):
            if not holding and random.random() < p_gap:
                dut.s_axis_tvalid.value = 0
            else:
                dut.s_axis_tvalid.value = 1
                dut.s_axis_tdata.value = f[i]
                dut.s_axis_tlast.value = int(i == len(f) - 1)
                holding = True
            await ReadOnly()                  # let combinational tready settle
            fire = dut.s_axis_tvalid.value == 1 and dut.s_axis_tready.value == 1
            await RisingEdge(dut.aclk)
            if fire:
                i += 1
                holding = False
    dut.s_axis_tvalid.value = 0
    dut.s_axis_tlast.value = 0


async def collect(dut, n_packets, out, p_stall=0.0):
    """AXI-Stream sink. Groups output bytes into packets on tlast."""
    cur = []
    while len(out) < n_packets:
        dut.m_axis_tready.value = 0 if random.random() < p_stall else 1
        await ReadOnly()
        if dut.m_axis_tvalid.value == 1 and dut.m_axis_tready.value == 1:
            cur.append(int(dut.m_axis_tdata.value))
            if dut.m_axis_tlast.value == 1:
                out.append(bytes(cur))
                cur = []
        await RisingEdge(dut.aclk)


async def run(dut, frames, p_gap=0.0, p_stall=0.0):
    cocotb.start_soon(Clock(dut.aclk, 10, "ns").start())
    await reset(dut)

    exp = [e for e in (expected_output(f) for f in frames) if e is not None]
    got = []
    cocotb.start_soon(drive(dut, frames, p_gap))
    await with_timeout(collect(dut, len(exp), got, p_stall), 2_000_000, "ns")

    # nothing extra may come out afterwards
    dut.m_axis_tready.value = 1
    for _ in range(200):
        await ReadOnly()
        assert dut.m_axis_tvalid.value == 0, "DUT output extra bytes after the last expected packet"
        await RisingEdge(dut.aclk)

    for k, (g, e) in enumerate(zip(got, exp)):
        assert g == e, f"packet {k}: got {len(g)} bytes {g[:16]!r}..., expected {len(e)} bytes {e[:16]!r}..."
    dut._log.info(f"{len(frames)} frames in, {len(exp)} payloads out, all correct")


# --------------------------------------------------------------------------- tests
@cocotb.test()
async def t1_hello_fpga(dut):
    """60-byte frame with padding -> exactly the 10 payload bytes."""
    await run(dut, [udp_frame(b"hello fpga")])


@cocotb.test()
async def t2_big_payload(dut):
    """200-byte payload, no padding."""
    await run(dut, [udp_frame(random_payload(200))])


@cocotb.test()
async def t3_not_udp(dut):
    """ARP and ICMP produce nothing; the UDP frame after them still works."""
    await run(dut, [arp_frame(), icmp_frame(), udp_frame(b"after")])


@cocotb.test()
async def t4_fragments(dut):
    """MF flag set, or non-zero fragment offset -> dropped."""
    await run(dut, [udp_frame(b"frag1", flags="MF"),
                    udp_frame(b"frag2", frag=10),
                    udp_frame(b"whole")])


@cocotb.test()
async def t5_one_byte(dut):
    """1-byte payload -> 1 byte out with tlast."""
    await run(dut, [udp_frame(b"Z")])


@cocotb.test()
async def t6_truncated(dut):
    """Cut mid-payload -> bytes so far with tlast; cut mid-header -> nothing."""
    full = udp_frame(random_payload(100))
    await run(dut, [full[:60], full[:20], udp_frame(b"next one")])


@cocotb.test()
async def t7_back_to_back_mix(dut):
    """Valid and invalid frames back to back, no gaps."""
    frames = [udp_frame(b"a"), arp_frame(), udp_frame(random_payload(300)),
              icmp_frame(), udp_frame(b"hello fpga"), udp_frame(b"x", flags="MF"),
              udp_frame(random_payload(47))]
    await run(dut, frames)


@cocotb.test()
async def t8_random_stalls(dut):
    """300 random frames with random tvalid gaps and random tready stalls."""
    random.seed(1234)
    makers = [
        lambda: udp_frame(random_payload(random.randint(1, 400))),
        lambda: udp_frame(random_payload(random.randint(1, 20))),
        arp_frame,
        icmp_frame,
        lambda: udp_frame(random_payload(30), flags="MF"),
        lambda: udp_frame(random_payload(80))[: random.randint(15, 100)],   # truncated
    ]
    frames = [random.choice(makers)() for _ in range(300)]
    await run(dut, frames, p_gap=0.3, p_stall=0.3)

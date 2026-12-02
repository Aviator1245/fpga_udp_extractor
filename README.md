# UDP Extractor (FPGA, PYNQ-Z1)

A hardware UDP payload extractor written in Verilog, running on a Zynq-7020 (PYNQ-Z1).
`udp_extract` takes raw Ethernet frames as an AXI-Stream, validates the Ethernet/IPv4/UDP headers on the fly,
and outputs only the UDP payload. Headers, padding and non-UDP traffic are dropped in hardware.
It is the first stage of a larger FPGA packet-processing engine.

Verified in simulation (cocotb + Scapy, random backpressure) and on real hardware with live network traffic:

```
in 60 bytes, out 8 bytes, payload match: True, out: b'packet 0'
in 60 bytes, out 8 bytes, payload match: True, out: b'packet 1'
...
```

## How packets reach the FPGA

The PYNQ-Z1's Ethernet port is wired to the ARM processing system (PS), so packets enter through Linux
and are handed to the programmable logic (PL) with an AXI DMA:

<p align="center">
  <img src="docs/sys_architecture.png" alt="Data path: sender → PS Ethernet MAC → Linux → DDR → AXI DMA → udp_extract → AXI DMA → DDR → Linux" width="800">
</p>

- **Control path:** CPU → `M_AXI_GP0` → AXI SmartConnect → DMA registers (AXI-Lite, base `0x4040_0000`)
- **Data path:** DMA ↔ AXI Interconnect ↔ `S_AXI_HP0` ↔ DDR
- **Stream path:** DMA `M_AXIS_MM2S` → `udp_extract` → DMA `S_AXIS_S2MM`
- Completion is detected by polling (no interrupts).

The DMA path is a hardware test harness: it gets real packets into the RTL. The RTL itself sees a standard
AXI-Stream frame (dst MAC first, no preamble/FCS), the same interface a MAC IP core would present on a line-side design.

## udp_extract

8-bit AXI-Stream in (`s_axis_*`), 8-bit AXI-Stream out (`m_axis_*`), `aclk` / `aresetn`.

**Design:** a skid buffer whose push is gated by a `keep` signal.

- A byte counter advances on every accepted input byte (`tvalid && tready`) and resets on input `tlast`.
- Header fields are checked as they stream past, at fixed byte offsets:

  | Bytes | Check |
  |---|---|
  | 12–13 | EtherType = `0x0800` (IPv4) |
  | 14 | `0x45` (IPv4, 20-byte header, no options) |
  | 16–17 | IP total length (captured) |
  | 20–21 | not a fragment (MF = 0, fragment offset = 0) |
  | 23 | protocol = `0x11` (UDP) |
  | 38–39 | UDP length → payload end = `33 + udp_length`; must fit inside the IP length |

- Bytes `42 … payload_end` of a valid frame are pushed to the output. Everything else (headers, Ethernet
  padding, invalid frames) is consumed and discarded.
- `m_axis_tlast` is generated on the last payload byte, or on the input `tlast` if the frame is truncated.
- `s_axis_tready = !keep || !skid_valid`: discarded bytes are always accepted, and ready depends only on
  registers (no combinational path from `m_axis_tready` to `s_axis_tready`).
- Throughput: 1 byte/cycle (800 Mb/s at 100 MHz). The output is registered.

`skid_buffer.v` is the plain AXI-Stream skid buffer this module is built from.

## Repository layout

```
rtl/        Verilog sources (udp_extract.v, skid_buffer.v)
sim/        cocotb testbench + Makefile
vivado/     block design exported as Tcl (eth_dma_bd.tcl)
board/      Python scripts that run on the PYNQ
bitstream/  prebuilt eth_dma.bit + eth_dma.hwh
docs/       diagrams
```

## Simulation

Requirements: Icarus Verilog, Python 3, cocotb, Scapy.

```
sudo apt install iverilog python3-venv
python3 -m venv ~/venvs/cocotb && source ~/venvs/cocotb/bin/activate
pip install cocotb scapy

cd sim
make                                   # all tests
make COCOTB_TEST_FILTER=t1_hello_fpga  # one test
make WAVES=1                           # dump a waveform
```

Frames are built with Scapy and checked against a Python reference model:

| Test | What it checks |
|---|---|
| `t1_hello_fpga` | 60-byte frame with padding → exactly the 10 payload bytes |
| `t2_big_payload` | 200-byte payload, no padding |
| `t3_not_udp` | ARP and ICMP produce nothing |
| `t4_fragments` | IP fragments are dropped |
| `t5_one_byte` | 1-byte payload, `tlast` on it |
| `t6_truncated` | frames cut mid-payload and mid-header |
| `t7_back_to_back_mix` | valid and invalid frames with no gaps |
| `t8_random_stalls` | 300 random frames with random `tvalid` gaps and `tready` stalls on both sides |

## Building the bitstream

Tools: Vivado 2026.1 and the PYNQ-Z1 board files (install them into `<Vivado>/data/boards/board_files/`).

1. Create an RTL project for the **PYNQ-Z1** board.
2. Add `rtl/udp_extract.v` as a design source.
3. In the Tcl console: `source vivado/eth_dma_bd.tcl` (recreates the block design).
4. Create the HDL wrapper (let Vivado manage it), then Generate Bitstream.
5. Copy the bitstream and hardware handoff with the **same base name**:
   - `<proj>.runs/impl_1/eth_dma_wrapper.bit` → `eth_dma.bit`
   - `<proj>.gen/sources_1/bd/eth_dma/hw_handoff/eth_dma.hwh` → `eth_dma.hwh`

Or use the prebuilt files in `bitstream/`.

## Running on the board

Board: PYNQ-Z1 with the PYNQ v3.1.1 image, connected to the same network as the sender.

```
# copy files to the board
scp bitstream/eth_dma.bit bitstream/eth_dma.hwh board/*.py xilinx@<board-ip>:~/eth_dma/

# on the board (programming the FPGA and raw sockets need root)
sudo -i
python3 /home/xilinx/eth_dma/eth_to_fpga.py
```

From another machine on the network, send test packets to UDP port 5000:

```
python3 -c "import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); [s.sendto(f'packet {i}'.encode(), ('<board-ip>', 5000)) for i in range(5)]"
```

Other scripts:
- `loopback_test.py`: pushes 64 known bytes through the DMA path
- `dump_frame.py`: prints a captured frame one byte per line with the name of each field



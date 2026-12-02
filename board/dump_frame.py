import socket

# raw socket: gives us whole Ethernet frames, starting at the dest MAC
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
s.bind(("eth0", 0))

def field(i, ihl):
    ip_end = 14 + ihl * 4          # where the IP header ends (34 if IHL=5)
    if i < 6:          return "Eth  dest MAC"
    if i < 12:         return "Eth  src MAC"
    if i < 14:         return "Eth  EtherType"
    if i == 14:        return "IP   version + IHL"
    if i == 15:        return "IP   DSCP/ECN"
    if i < 18:         return "IP   total length"
    if i < 20:         return "IP   identification"
    if i < 22:         return "IP   flags + frag offset"
    if i == 22:        return "IP   TTL"
    if i == 23:        return "IP   protocol"
    if i < 26:         return "IP   header checksum"
    if i < 30:         return "IP   src IP"
    if i < 34:         return "IP   dst IP"
    if i < ip_end:     return "IP   options"
    if i < ip_end + 2: return "UDP  src port"
    if i < ip_end + 4: return "UDP  dst port"
    if i < ip_end + 6: return "UDP  length"
    if i < ip_end + 8: return "UDP  checksum"
    return "data"

print("waiting for a UDP packet to port 5000...")
while True:
    f = s.recv(2048)
    # keep only IPv4 + UDP + dst port 5000, skip everything else (SSH etc.)
    if len(f) < 42 or f[12:14] != b"\x08\x00" or f[23] != 0x11:
        continue
    ihl = f[14] & 0x0F
    u = 14 + ihl * 4
    if int.from_bytes(f[u+2:u+4], "big") != 5000:
        continue

    ip_total = int.from_bytes(f[16:18], "big")
    real_end = 14 + ip_total       # bytes past this are padding
    print(f"frame length {len(f)} bytes\n")
    print(" byte  hex  dec  chr  field")
    for i, b in enumerate(f):
        name = field(i, ihl) if i < real_end else "padding"
        ch = chr(b) if 32 <= b < 127 else "."
        print(f"{i:5d}   {b:02x}  {b:3d}   {ch}   {name}")
    break

"""Virtual e1000 NIC + virtual LAN server for AIOS VComputer.

The LAN is self-serving: DHCP, ARP, ICMP echo, DNS and an HTTP server
live inside the virtual computer, so the guest OS gets a working network
with no host networking at all. Guest 10.0.2.15, gateway/DHCP 10.0.2.2,
DNS 10.0.2.3, HTTP host 10.0.2.100.
"""
import struct, socket

BAR = 0xFEBC0000
MAC = bytes([0x52,0x54,0x00,0x12,0x34,0x56])
SRV_MAC = bytes([0x52,0x54,0x00,0x12,0x34,0x02])
GUEST_IP = bytes([10,0,2,15]); GW_IP = bytes([10,0,2,2])
DNS_IP = bytes([10,0,2,3]); HTTP_IP = bytes([10,0,2,100])

def csum(data):
    if len(data) % 2: data += b'\0'
    s = sum(struct.unpack('>%dH' % (len(data)//2), data))
    while s >> 16: s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF

class E1000:
    def __init__(self, machine):
        self.m = machine
        self.regs = {}
        self.rx_head = 0; self.tx_head = 0
        self.tcp = {}   # (src_ip,src_port) -> dict
        self.frames_tx = 0; self.frames_rx = 0
        self.log = []
        self.nat_enabled = True
        self.port_forwards = []   # [(host_port, guest_ip_bytes, guest_port)]
        self._fwd_socks = []
        self.nat_log = []
    # MMIO
    def read(self, off, n):
        if off == 0x08: v = 0x80080783  # STATUS: link up (bit1) + FD
        elif off == 0x5400: v = int.from_bytes(MAC[:4],'little')
        elif off == 0x5404: v = int.from_bytes(MAC[4:],'little') | (1<<31)
        elif off == 0x2810: v = self.rx_head
        elif off == 0x3810: v = self.tx_head
        else: v = self.regs.get(off & ~3, 0)
        return (v >> (8*(off & 3))) & ((1<<(8*n))-1)
    def write(self, off, val, n):
        off &= ~3
        if off == 0x00 and val & (1<<26):  # RST
            self.regs.clear(); return
        self.regs[off] = val & 0xFFFFFFFF
        if off == 0x3818: self._tx_kick(val)
        if off == 0x2818: pass  # RDT: guest returned descriptors
    def _ring(self, base_reg):
        lo = self.regs.get(base_reg,0); hi = self.regs.get(base_reg+4,0)
        return lo | (hi<<32)
    def _tx_kick(self, tail):
        base = self._ring(0x3800); length = self.regs.get(0x3808,0)
        ndesc = max(1, length//16)
        while self.tx_head != tail % ndesc:
            desc = self.m.phys_read(base + self.tx_head*16, 16)
            addr = struct.unpack_from('<Q',desc,0)[0]
            flen = struct.unpack_from('<H',desc,8)[0]
            frame = self.m.phys_read(addr, flen)
            # mark descriptor done
            self.m.phys_write(base + self.tx_head*16 + 12, bytes([1]))
            self.tx_head = (self.tx_head+1) % ndesc
            self.frames_tx += 1
            self._lan(frame)
    def deliver(self, frame):
        base = self._ring(0x2800); length = self.regs.get(0x2808,0)
        if not base or not length: return
        ndesc = length//16
        tail = self.regs.get(0x2818, ndesc-1)
        idx = (self.rx_head) % ndesc
        desc = self.m.phys_read(base + idx*16, 16)
        addr = struct.unpack_from('<Q',desc,0)[0]
        if not addr: return
        frame = frame.ljust(60,b'\0')
        self.m.phys_write(addr, frame)
        self.m.phys_write(base + idx*16 + 8, struct.pack('<H',len(frame)))
        self.m.phys_write(base + idx*16 + 12, bytes([0x03]))  # DD|EOP
        self.rx_head = (idx+1) % ndesc
        self.frames_rx += 1
    # ---- virtual LAN ----
    def _eth(self, dst, src, typ, payload):
        self.deliver(dst+src+struct.pack('>H',typ)+payload)
    def _ip(self, src, dst, proto, payload, dst_mac=MAC):
        hdr = struct.pack('>BBHHHBBH',0x45,0,20+len(payload),0x4242,0x4000,64,proto,0)+src+dst
        hdr = hdr[:10]+struct.pack('>H',csum(hdr))+hdr[12:]
        self._eth(dst_mac, SRV_MAC, 0x0800, hdr+payload)
    def _udp(self, src, dst, sport, dport, data, dst_mac=MAC):
        seg = struct.pack('>HHHH',sport,dport,8+len(data),0)+data
        pseudo = src+dst+struct.pack('>BBH',0,17,len(seg))
        seg = seg[:6]+struct.pack('>H',csum(pseudo+seg))+seg[8:]
        self._ip(src,dst,17,seg,dst_mac)
    def _lan(self, frame):
        if len(frame) < 14: return
        dst, src, typ = frame[:6], frame[6:12], struct.unpack('>H',frame[12:14])[0]
        p = frame[14:]
        if typ == 0x0806 and len(p) >= 28:  # ARP
            oper = struct.unpack('>H',p[6:8])[0]
            spa, tpa = p[14:18], p[24:28]
            if oper == 1:
                reply = struct.pack('>HHBBH',1,0x0800,6,4,2)+SRV_MAC+tpa+src+spa
                self._eth(src,SRV_MAC,0x0806,reply); self.log.append('arp')
            return
        if typ != 0x0800 or len(p) < 20: return
        ihl = (p[0]&0xF)*4; proto = p[9]; sip, dip = p[12:16], p[16:20]
        body = p[ihl:struct.unpack('>H',p[2:4])[0]]
        if proto == 1 and len(body) >= 8 and body[0] == 8:  # ICMP echo
            reply = bytes([0,0])+b'\0\0'+body[4:]
            reply = reply[:2]+struct.pack('>H',csum(reply))+reply[4:]
            self._ip(dip,sip,1,reply); self.log.append('icmp'); return
        if proto == 17 and len(body) >= 8:
            sport,dport = struct.unpack('>HH',body[:4]); data = body[8:]
            if dport == 67: self._dhcp(data, src)
            elif dport == 53: self._dns(data, sip, sport)
            return
        if proto == 6 and len(body) >= 20:
            self._tcp(sip,dip,body)
    def _dhcp(self, d, guest_mac):
        if len(d) < 240: return
        xid = d[4:8]; chaddr = d[28:44]
        msg = None; i = 240
        while i < len(d):
            opt = d[i]; i += 1
            if opt == 255: break
            if opt == 0: continue
            if i >= len(d): break
            olen = d[i]; i += 1
            if opt == 53 and olen: msg = d[i]
            i += olen
        reply_type = 2 if msg == 1 else 5 if msg == 3 else None
        if not reply_type: return
        bootp = bytearray(240)
        bootp[0] = 2; bootp[1] = 1; bootp[2] = 6
        bootp[4:8] = xid; bootp[16:20] = GUEST_IP; bootp[20:24] = GW_IP
        bootp[28:44] = chaddr
        bootp[236:240] = bytes([99,130,83,99])
        opts = bytes([53,1,reply_type, 54,4])+GW_IP+bytes([1,4,255,255,255,0,3,4])+GW_IP+bytes([6,4])+DNS_IP+bytes([51,4,0,0,0x0e,0x10,255])
        self._udp(GW_IP, bytes([255,255,255,255]), 67, 68, bytes(bootp)+opts,
                  dst_mac=bytes([255]*6))
        self.log.append('dhcp-offer' if reply_type==2 else 'dhcp-ack')
    def _dns(self, d, sip, sport):
        if len(d) < 12: return
        if self.nat_enabled:
            try:
                sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); sk.settimeout(2)
                sk.sendto(d, ('1.1.1.1',53)); resp,_ = sk.recvfrom(2048); sk.close()
                if len(resp) >= 12 and resp[:2] == d[:2]:
                    self._udp(DNS_IP, sip, 53, sport, resp); self.log.append('dns-nat'); return
            except Exception as e:
                self.nat_log.append(f'dns forward failed: {e}')
        tid = d[:2]; qd = struct.unpack('>H',d[4:6])[0]
        i = 12
        for _ in range(qd):
            while i < len(d) and d[i]: i += d[i]+1
            i += 5
        question = d[12:i]
        answer = b'\xc0\x0c'+struct.pack('>HHIH',1,1,300,4)+HTTP_IP
        resp = tid+struct.pack('>HHHHH',0x8180,qd,1,0,0)+question+answer
        self._udp(DNS_IP, sip, 53, sport, resp); self.log.append('dns')
    def _tcp(self, sip, dip, seg):
        if dip not in (GW_IP,DNS_IP,HTTP_IP,GUEST_IP) and self.nat_enabled:
            return self._tcp_nat(sip,dip,seg)
        sport,dport,seq,ack = struct.unpack('>HHII',seg[:12])
        doff = (seg[12]>>4)*4; flags = seg[13]; data = seg[doff:]
        key = (sip,sport,dport)
        st = self.tcp.setdefault(key, {'seq':1000,'ack':0})
        def send(fl, payload=b''):
            hdr = struct.pack('>HHIIBBHHH',dport,sport,st['seq'],st['ack'],
                              5<<4,fl,8192,0,0)
            pseudo = dip+sip+struct.pack('>BBH',0,6,len(hdr)+len(payload))
            chk = csum(pseudo+hdr+payload)
            hdr = hdr[:16]+struct.pack('>H',chk)+hdr[18:]
            self._ip(dip,sip,6,hdr+payload)
            st['seq'] = (st['seq']+len(payload)+(1 if fl&0x03 else 0)) & 0xFFFFFFFF
        if flags & 0x02:  # SYN
            st['seq'] = 1000; st['ack'] = (seq+1)&0xFFFFFFFF
            send(0x12); self.log.append('tcp-syn'); return
        if data:
            st['ack'] = (seq+len(data))&0xFFFFFFFF
            send(0x10)
            body = (b'AIOS VComputer virtual LAN HTTP server\n'
                    b'This page was served by our own virtual computer,\n'
                    b'not QEMU, not the host network.\n')
            resp = (b'HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n'
                    b'Content-Length: '+str(len(body)).encode()+b'\r\n\r\n'+body)
            send(0x18, resp); send(0x11)
            self.log.append('http')
        elif flags & 0x01:
            st['ack'] = (seq+1)&0xFFFFFFFF; send(0x11)

    # ---- NAT: guest TCP -> real internet via host sockets ----
    def _tcp_nat(self, sip, dip, seg):
        sport,dport,seq,ack = struct.unpack('>HHII',seg[:12])
        doff=(seg[12]>>4)*4; flags=seg[13]; data=seg[doff:]
        key=(sip,sport,dip,dport)
        st=self.tcp.setdefault(key,{'seq':2000,'ack':0,'sock':None})
        def send(fl,payload=b''):
            hdr=struct.pack('>HHIIBBHHH',dport,sport,st['seq'],st['ack'],5<<4,fl,8192,0,0)
            pseudo=dip+sip+struct.pack('>BBH',0,6,len(hdr)+len(payload))
            hdr=hdr[:16]+struct.pack('>H',csum(pseudo+hdr+payload))+hdr[18:]
            self._ip(dip,sip,6,hdr+payload)
            st['seq']=(st['seq']+len(payload)+(1 if fl&3 else 0))&0xFFFFFFFF
        if flags & 0x02:
            st['ack']=(seq+1)&0xFFFFFFFF
            try:
                sk=socket.create_connection((socket.inet_ntoa(dip),dport),timeout=4)
                sk.settimeout(4); st['sock']=sk
                self.nat_log.append(f"nat connect {socket.inet_ntoa(dip)}:{dport} ok")
                send(0x12)
            except Exception as e:
                self.nat_log.append(f"nat connect {socket.inet_ntoa(dip)}:{dport} failed: {e}")
                send(0x14)  # RST+ACK
            return
        if data and st.get('sock'):
            st['ack']=(seq+len(data))&0xFFFFFFFF; send(0x10)
            try:
                st['sock'].sendall(data)
                chunks=[]
                while True:
                    try:
                        c=st['sock'].recv(8192)
                    except socket.timeout:
                        break
                    if not c: break
                    chunks.append(c)
                    if sum(len(x) for x in chunks)>65536: break
                resp=b''.join(chunks)
                for i in range(0,len(resp),1200):
                    send(0x18,resp[i:i+1200])
                send(0x11)
                self.nat_log.append(f'nat relay {len(data)}->{len(resp)} bytes')
            except Exception as e:
                self.nat_log.append(f'nat relay failed: {e}'); send(0x14)
            return
        if flags & 0x01:
            st['ack']=(seq+1)&0xFFFFFFFF; send(0x11)
            if st.get('sock'):
                try: st['sock'].close()
                except Exception: pass
    def start_port_forwards(self):
        """Listen on host ports; on connect, inject SYN to guest (PARTIAL:
        full bidirectional relay needs guest TCP server; SYN+data queued)."""
        for host_port, guest_ip, guest_port in self.port_forwards:
            sk=socket.socket(); sk.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sk.bind(('127.0.0.1',host_port)); sk.listen(4); sk.setblocking(False)
            self._fwd_socks.append((sk,guest_ip,guest_port))
        return len(self._fwd_socks)
    def poll_port_forwards(self):
        for sk,gip,gport in self._fwd_socks:
            try:
                conn,addr=sk.accept()
            except BlockingIOError:
                continue
            seg=struct.pack('>HHIIBBHHH',addr[1],gport,3000,0,5<<4,0x02,8192,0,0)
            pseudo=GW_IP+gip+struct.pack('>BBH',0,6,len(seg))
            seg=seg[:16]+struct.pack('>H',csum(pseudo+seg))+seg[18:]
            self._ip(GW_IP,gip,6,seg)
            self.nat_log.append(f'port-forward connect from {addr} -> guest {gport}')
            conn.close()

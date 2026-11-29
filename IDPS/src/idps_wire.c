#include "canidps.h"
#include <string.h>
static void put(unsigned char *p,uint64_t v,unsigned n) { for (unsigned i=0;i<n;++i) { p[n-1-i]=(unsigned char)v; v>>=8; } }
static uint64_t get(const unsigned char *p,unsigned n) { uint64_t v=0; for (unsigned i=0;i<n;++i) v=(v<<8)|p[i]; return v; }
static void header(unsigned char *p,unsigned n,unsigned kind) { memset(p,0,n); memcpy(p,"CIDP",4); put(p+4,1,2); put(p+6,kind,2); }
int canidps_encode(unsigned char p[CANIDPS_PACKET_SIZE],const canidps_frame *f,unsigned kind,unsigned action,unsigned flags)
{
    if (!p || !f || !f->sequence || !f->interface_name[0] || !memchr(f->interface_name,0,16) ||
        kind<1 || kind>3 || action>3 || flags>1) return -1;
    header(p,CANIDPS_PACKET_SIZE,kind); put(p+8,f->sequence,8); put(p+16,f->timestamp_ns,8);
    put(p+24,f->can_id,4); put(p+28,f->status,4); p[32]=f->dlc; p[33]=(unsigned char)action; p[39]=(unsigned char)flags;
    memcpy(p+40,f->data,8); memcpy(p+48,f->definition_hash,32); memcpy(p+80,f->interface_name,strlen(f->interface_name)); return 0;
}
int canidps_decode(const unsigned char *p,size_t n,canidps_frame *f,unsigned *kind,unsigned *action,unsigned *flags)
{
    if (!p || !f || !kind || !action || !flags || n!=96 || memcmp(p,"CIDP\0\1",6) || get(p+6,2)<1 ||
        get(p+6,2)>3 || !get(p+8,8) || p[33]>3 || p[39]>1 || !p[80] || !memchr(p+80,0,16)) return -1;
    for (unsigned i=34;i<39;++i) if (p[i]) return -1;
    size_t len=strlen((const char *)p+80);
    for (size_t i=80+len;i<96;++i) if (p[i]) return -1;
    memset(f,0,sizeof(*f)); f->sequence=get(p+8,8); f->timestamp_ns=get(p+16,8);
    f->can_id=(uint32_t)get(p+24,4); f->status=(uint32_t)get(p+28,4); f->dlc=p[32];
    memcpy(f->data,p+40,8); memcpy(f->definition_hash,p+48,32); memcpy(f->interface_name,p+80,16);
    *kind=(unsigned)get(p+6,2); *action=p[33]; *flags=p[39]; return 0;
}
int canidps_encode_reply(unsigned char p[CANIDPS_REPLY_SIZE],uint64_t seq,unsigned verdict,const unsigned char hash[32])
{
    if (!p || !seq || verdict>2 || !hash) return -1;
    header(p,CANIDPS_REPLY_SIZE,0); put(p+8,seq,8); put(p+16,verdict,4); memcpy(p+24,hash,32); return 0;
}
int canidps_decode_reply(const unsigned char *p,size_t n,uint64_t *seq,unsigned *verdict,unsigned char hash[32])
{
    if (!p || !seq || !verdict || !hash || n!=56 || memcmp(p,"CIDP\0\1\0\0",8) || !get(p+8,8) || get(p+16,4)>2 || get(p+20,4)) return -1;
    *seq=get(p+8,8); *verdict=(unsigned)get(p+16,4); memcpy(hash,p+24,32); return 0;
}
int canidps_unhex(const char *s,unsigned char *out,size_t n)
{
    if (!s || !out || strlen(s)!=2*n) return -1;
    for (size_t i=0;i<n;++i) { unsigned v=0;
        for (unsigned j=0;j<2;++j) { char c=s[2*i+j]; unsigned digit;
            if (c>='0' && c<='9') digit=(unsigned)(c-'0'); else if (c>='a' && c<='f') digit=(unsigned)(c-'a'+10); else return -1;
            v=v*16+digit;
        } out[i]=(unsigned char)v;
    } return 0;
}

#include "canidps.h"
#include <stdio.h>
#include <string.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); return 1; } } while (0)
int main(void)
{
    canidps_frame f={0},g={0}; unsigned kind=0,action=0,flags=0;
    unsigned char raw[CANIDPS_PACKET_SIZE],reply[CANIDPS_REPLY_SIZE],hash[32]={0};
    f.sequence=UINT64_C(0x0102030405060708); f.timestamp_ns=9; f.can_id=0x100;
    f.status=3; f.dlc=7; f.data[0]=0xab; strcpy(f.interface_name,"vxcan_gw");
    CHECK(canidps_encode(raw,&f,CANIDPS_QUERY,0,0)==0);
    const unsigned char prefix[]={0x43,0x49,0x44,0x50,0,1,0,2,1,2,3,4,5,6,7,8};
    CHECK(memcmp(raw,prefix,sizeof(prefix))==0);
    CHECK(raw[26]==1 && raw[27]==0 && raw[31]==3 && raw[32]==7 && raw[40]==0xab);
    CHECK(canidps_decode(raw,sizeof(raw),&g,&kind,&action,&flags)==0);
    CHECK(kind==CANIDPS_QUERY && g.sequence==f.sequence && g.timestamp_ns==9);
    CHECK(g.status==3 && g.dlc==7 && !strcmp(g.interface_name,"vxcan_gw"));
    raw[34]=1; CHECK(canidps_decode(raw,sizeof(raw),&g,&kind,&action,&flags)<0); raw[34]=0;
    CHECK(canidps_encode(raw,&f,CANIDPS_APPLIED,CANIDPS_DROPPED,1)==0);
    CHECK(raw[33]==2 && raw[39]==1 && raw[34]==0 && raw[38]==0);
    CHECK(canidps_decode(raw,sizeof(raw),&g,&kind,&action,&flags)==0 && action==2 && flags==1);
    CHECK(canidps_decode(raw,sizeof(raw)-1,&g,&kind,&action,&flags)<0);
    f.dlc=255; CHECK(canidps_encode(raw,&f,CANIDPS_OBSERVATION,1,0)==0);
    CHECK(canidps_decode(raw,sizeof(raw),&g,&kind,&action,&flags)==0 && g.dlc==255);
    /* A malformed CAN payload is evidence, not a transport failure. */
    CHECK(canidps_encode_reply(reply,8,CANIDPS_DROP,hash)==0);
    uint64_t sequence=0; unsigned decision=99; unsigned char got[32];
    CHECK(canidps_decode_reply(reply,sizeof(reply),&sequence,&decision,got)==0);
    CHECK(sequence==8 && decision==CANIDPS_DROP && !memcmp(hash,got,32));
    reply[7]=1; CHECK(canidps_decode_reply(reply,sizeof(reply),&sequence,&decision,got)<0);
    puts("IDPS wire tests passed"); return 0;
}

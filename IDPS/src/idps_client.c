#define _GNU_SOURCE
#include "canidps.h"
#include <errno.h>
#include <limits.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

struct canidps_client {
    int fd,enforce,reconnect,attempted;
    uint64_t timeout_ns,pending;
    char path[sizeof(((struct sockaddr_un *)0)->sun_path)];
    unsigned char policy_hash[32];
    canidps_client_stats stats;
};
static uint64_t clock_ns(void) { struct timespec t; if (clock_gettime(CLOCK_MONOTONIC,&t)) return 0; return (uint64_t)t.tv_sec*1000000000u+(uint64_t)t.tv_nsec; }
static void failed(canidps_client *c) { if (c->fd>=0) close(c->fd); c->fd=-1; c->pending=0; ++c->stats.failures; }
static int ready(int fd,short events,uint64_t deadline)
{
    for (;;) { uint64_t now=clock_ns(); if (!now || now>=deadline) return -1;
        uint64_t ms=(deadline-now+999999)/1000000;
        struct pollfd p={fd,events,0}; int n=poll(&p,1,ms>INT_MAX ? INT_MAX:(int)ms);
        if (n<0 && errno==EINTR) continue;
        if (n<=0 || (p.revents&(POLLERR|POLLHUP|POLLNVAL))) return -1;
        return p.revents&events ? 0:-1;
    }
}
static int connect_peer(canidps_client *c,uint64_t deadline)
{
    if (c->fd>=0) return 0;
    if (c->attempted && !c->reconnect) return -1;
    c->attempted=1;
    struct stat st;
    if (lstat(c->path,&st) || !S_ISSOCK(st.st_mode) || st.st_uid!=geteuid() || (st.st_mode&0077)) return -1;
    int fd=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_NONBLOCK|SOCK_CLOEXEC,0); if (fd<0) return -1;
    struct sockaddr_un address={0}; address.sun_family=AF_UNIX; strcpy(address.sun_path,c->path);
    if (connect(fd,(struct sockaddr *)&address,sizeof(address))) {
        if (errno!=EINPROGRESS || !c->enforce || ready(fd,POLLOUT,deadline)) { close(fd); return -1; }
        int error=0; socklen_t length=sizeof(error);
        if (getsockopt(fd,SOL_SOCKET,SO_ERROR,&error,&length) || error) { close(fd); return -1; }
    }
    struct ucred peer; socklen_t length=sizeof(peer);
    if (getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&peer,&length) || peer.uid!=geteuid()) { close(fd); return -1; }
    c->fd=fd; return 0;
}
canidps_client *canidps_client_create(const char *path,int enforce,uint64_t timeout_us,const char *hash,int reconnect)
{
    if (!path || path[0]!='/' || strlen(path)>=sizeof(((struct sockaddr_un *)0)->sun_path) ||
        (enforce!=0 && enforce!=1) || (reconnect!=0 && reconnect!=1) ||
        (enforce && (!timeout_us || timeout_us>CANIDPS_MAX_TIMEOUT_US)) || (!enforce && (timeout_us || hash))) return NULL;
    canidps_client *c=calloc(1,sizeof(*c)); if (!c) return NULL;
    if (enforce && canidps_unhex(hash,c->policy_hash,32)) { free(c); return NULL; }
    c->fd=-1; c->enforce=enforce; c->reconnect=reconnect; c->timeout_ns=timeout_us*1000; strcpy(c->path,path); return c;
}
unsigned canidps_client_decide(canidps_client *c,const canidps_frame *f)
{
    if (!c || !f || !c->enforce) return CANIDPS_BYPASS;
    ++c->stats.queries;
    uint64_t begin=clock_ns(),deadline=begin+c->timeout_ns;
    unsigned result=CANIDPS_BYPASS; unsigned char packet[96],reply[57],hash[32];
    if (deadline<begin || canidps_encode(packet,f,CANIDPS_QUERY,0,0) || connect_peer(c,deadline)) goto bad;
    for (;;) { if (clock_ns()>=deadline) goto bad;
        ssize_t n=send(c->fd,packet,sizeof(packet),MSG_DONTWAIT|MSG_NOSIGNAL);
        if (n==(ssize_t)sizeof(packet)) break;
        if (n<0 && errno==EINTR) continue;
        if (n>=0 || (errno!=EAGAIN && errno!=EWOULDBLOCK) || ready(c->fd,POLLOUT,deadline)) goto bad;
    }
    for (;;) { if (clock_ns()>=deadline) goto bad;
        ssize_t n=recv(c->fd,reply,sizeof(reply),MSG_DONTWAIT); uint64_t sequence;
        if (n<0 && errno==EINTR) continue;
        if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK)) { if (!ready(c->fd,POLLIN,deadline)) continue; goto bad; }
        if (n<0 || canidps_decode_reply(reply,(size_t)n,&sequence,&result,hash) ||
            sequence!=f->sequence || memcmp(hash,c->policy_hash,32) || result==CANIDPS_ERROR || clock_ns()>deadline) goto bad;
        c->pending=f->sequence; if (result==CANIDPS_DROP) ++c->stats.drop_candidates; break;
    }
    goto done;
bad: failed(c); ++c->stats.bypasses; result=CANIDPS_BYPASS;
done: {
        uint64_t elapsed=clock_ns()-begin;
        if (elapsed>c->stats.max_query_ns) c->stats.max_query_ns=elapsed;
    } return result;
}
int canidps_client_applied(canidps_client *c,const canidps_frame *f,unsigned action,int bypassed)
{
    if (!c || !f) return -1;
    ++c->stats.observations; unsigned kind=c->pending==f->sequence ? CANIDPS_APPLIED:CANIDPS_OBSERVATION;
    unsigned char packet[96];
    if (canidps_encode(packet,f,kind,action,bypassed ? 1u:0u)) return -1;
    /* No connect, log write or peer receive is allowed to wait here. */
    if (connect_peer(c,0) || send(c->fd,packet,sizeof(packet),MSG_DONTWAIT|MSG_NOSIGNAL)!=(ssize_t)sizeof(packet)) {
        ++c->stats.queue_drops; if (kind==CANIDPS_APPLIED) ++c->stats.ack_failures;
        failed(c); return -1;
    }
    c->pending=0; ++c->stats.sent; return 0;
}
void canidps_client_get_stats(const canidps_client *c,canidps_client_stats *s) { if (s) { if (c) *s=c->stats; else memset(s,0,sizeof(*s)); } }
void canidps_client_destroy(canidps_client *c) { if (c) { if (c->fd>=0) close(c->fd); free(c); } }

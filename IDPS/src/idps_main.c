#define _GNU_SOURCE
#include "runtime.h"
#include "canidps.h"
#include <errno.h>
#include <getopt.h>
#include <inttypes.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

volatile sig_atomic_t rt_interrupted=0;
static void stop(int sig) { (void)sig; rt_interrupted=1; }
typedef struct pattern { unsigned id,dlc; unsigned char mask[8],value[8]; const char *name; struct pattern *next; } pattern;
typedef struct { json_object *doc; pattern *rules,*by_id[2048]; size_t count; unsigned char definition[32],hash[32]; char hash_hex[65]; } policy;
static json_object *item(json_object *o,const char *key) { json_object *v=NULL; if (json_object_is_type(o,json_type_object)) json_object_object_get_ex(o,key,&v); return v; }
static const char *string(json_object *o) { return json_object_is_type(o,json_type_string) && (size_t)json_object_get_string_len(o)==strlen(json_object_get_string(o)) ? json_object_get_string(o):NULL; }
static int number(json_object *o,unsigned max,unsigned *out) { if (!json_object_is_type(o,json_type_int) || json_object_get_int64(o)<0 || json_object_get_uint64(o)>max) return -1; *out=(unsigned)json_object_get_uint64(o); return 0; }
static int load_policy(policy *p,const char *path,int enforce)
{
    p->doc=rt_read_json(path,p->hash_hex); json_object *o=p->doc; unsigned version;
    const char *kind=string(item(o,"kind")),*purpose=string(item(o,"purpose"));
    json_object *rules=item(o,"rules");
    if (!json_object_is_type(o,json_type_object) || json_object_object_length(o)!=5 || number(item(o,"schema_version"),1,&version) || version!=1 ||
        !kind || strcmp(kind,"registered_frame_patterns") || !purpose ||
        (strcmp(purpose,"observation") && strcmp(purpose,"sil_test")) ||
        canidps_unhex(string(item(o,"definition_sha256")),p->definition,32) ||
        !json_object_is_type(rules,json_type_array) || canidps_unhex(p->hash_hex,p->hash,32)) return -1;
    p->count=json_object_array_length(rules);
    if (enforce && (strcmp(purpose,"sil_test") || !p->count)) return -1;
    p->rules=calloc(p->count ? p->count:1,sizeof(*p->rules)); if (!p->rules) return -1;
    for (size_t i=0;i<p->count;++i) {
        pattern *r=p->rules+i; json_object *e=json_object_array_get_idx(rules,i);
        r->name=string(item(e,"id"));
        if (!json_object_is_type(e,json_type_object) || json_object_object_length(e)!=5 || !r->name || !*r->name ||
            number(item(e,"can_id"),2047,&r->id) || number(item(e,"dlc"),8,&r->dlc) ||
            canidps_unhex(string(item(e,"mask")),r->mask,8) || canidps_unhex(string(item(e,"value")),r->value,8)) return -1;
        for (const char *s=r->name;*s;++s) if (!((*s>='A' && *s<='Z') || (*s>='0' && *s<='9') || *s=='_')) return -1;
        for (unsigned b=0;b<8;++b) if ((r->value[b] & (unsigned char)~r->mask[b]) || (b>=r->dlc && r->mask[b])) return -1;
        for (size_t j=0;j<i;++j) if (!strcmp(r->name,p->rules[j].name)) return -1;
        pattern **tail=&p->by_id[r->id]; while (*tail) tail=&(*tail)->next; *tail=r;
    } return 0;
}
static const pattern *match(const policy *p,const canidps_frame *f)
{
    if (f->status || f->can_id>2047 || f->dlc>8) return NULL;
    for (pattern *r=p->by_id[f->can_id];r;r=r->next) { if (r->dlc!=f->dlc) continue; unsigned i=0;
        while (i<8 && (f->data[i]&r->mask[i])==r->value[i]) ++i;
        if (i==8) return r;
    } return NULL;
}
static FILE *output(const char *dir,const char *name) { char *path=NULL; if (asprintf(&path,"%s/%s",dir,name)<0) return NULL; FILE *f=fopen(path,"wx"); free(path); if (f) setvbuf(f,NULL,_IOLBF,BUFSIZ); return f; }
static int record(FILE *file,const canidps_frame *f,const char *iface,const char *run,const char *hash,unsigned session,const char *kind,const char *rule,const char *action,unsigned bypass)
{
    char data[17]; for (unsigned i=0;i<8;++i) snprintf(data+2*i,3,"%02x",f->data[i]);
    return fprintf(file,"{\"schema_version\":1,\"experiment_id\":\"%s\",\"session\":%u,\"sequence\":%" PRIu64 ",\"timestamp_domain\":\"gateway_monotonic_ns\",\"source_timestamp_ns\":%" PRIu64 ",\"worker_received_ns\":%" PRIu64 ",\"interface\":%s,\"can_id\":%u,\"dlc\":%u,\"raw_data_8_bytes\":\"%s\",\"validation_status\":%u,\"policy_file_sha256\":\"%s\",\"kind\":\"%s\",\"rule_id\":\"%s\",\"action\":\"%s\",\"bypassed\":%s}\n",run,session,f->sequence,f->timestamp_ns,rt_clock_ns(),iface,f->can_id,f->dlc,data,f->status,hash,kind,rule,action,bypass ? "true":"false")<0 ? -1:0;
}
static int same_frame(const canidps_frame *a,const canidps_frame *b)
{
    return a->sequence==b->sequence && a->timestamp_ns==b->timestamp_ns && a->can_id==b->can_id && a->status==b->status && a->dlc==b->dlc &&
        !memcmp(a->data,b->data,8) && !memcmp(a->definition_hash,b->definition_hash,32) && !strcmp(a->interface_name,b->interface_name);
}
int main(int argc,char **argv)
{
    const char *path=NULL,*policy_path=NULL,*dir=NULL,*mode=NULL; int once=0;
    const struct option opts[]={{"socket",1,NULL,'s'},{"policy",1,NULL,'p'},{"output-dir",1,NULL,'o'},{"mode",1,NULL,'m'},{"once",0,NULL,'1'},{NULL,0,NULL,0}};
    int opt; while ((opt=getopt_long(argc,argv,"",opts,NULL))!=-1) {
        if (opt=='s') path=optarg; else if (opt=='p') policy_path=optarg; else if (opt=='o') dir=optarg; else if (opt=='m') mode=optarg; else if (opt=='1') once=1; else return 2;
    }
    if (!path || path[0]!='/' || strlen(path)>=sizeof(((struct sockaddr_un *)0)->sun_path) || !policy_path || !dir || !mode ||
        (strcmp(mode,"observe") && strcmp(mode,"enforce")) || optind!=argc) {
        fprintf(stderr,"canidpsd --socket ABSOLUTE_PATH --policy FILE --mode observe|enforce --output-dir NEW_DIR [--once]\n"); return 2;
    }
    int enforce=!strcmp(mode,"enforce"),result=2,fd=-1,bound=0; policy p={0};
    FILE *frames=NULL,*events=NULL,*applications=NULL;
    uint64_t count=0,candidates=0,applied=0,errors=0,unconfirmed=0,gaps=0; unsigned session=0;
    pid_t source_pid=-1; uint64_t source_sequence=0,source_time=0;
    int pending=0; canidps_frame previous={0};
    char *parent=strdup(path),*manifest_path=NULL; char run[33],exe[65]; unsigned char random[16];
    if (!parent || asprintf(&manifest_path,"%s/manifest.json",dir)<0) goto end;
    *strrchr(parent,'/')=0; struct stat st;
    if (stat(parent,&st) || !S_ISDIR(st.st_mode) || st.st_uid!=geteuid() || (st.st_mode&0077) || load_policy(&p,policy_path,enforce) ||
        getrandom(random,sizeof(random),0)!=(ssize_t)sizeof(random) || rt_hash_file("/proc/self/exe",exe) || mkdir(dir,0700)) goto end;
    for (unsigned i=0;i<16;++i) snprintf(run+2*i,3,"%02x",random[i]);
    frames=output(dir,"observations.jsonl"); events=output(dir,"ids-events.jsonl"); applications=output(dir,"applications.jsonl");
    if (!frames || !events || !applications) goto end;
    fd=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0); if (fd<0) goto end;
    struct sockaddr_un address={0}; address.sun_family=AF_UNIX; strcpy(address.sun_path,path);
    mode_t old=umask(0077); int rc=bind(fd,(struct sockaddr *)&address,sizeof(address)); umask(old);
    if (rc) goto end;
    bound=1; if (listen(fd,1)) goto end;
    struct sigaction sa={0}; sa.sa_handler=stop; sigemptyset(&sa.sa_mask); sigaction(SIGINT,&sa,NULL); sigaction(SIGTERM,&sa,NULL); signal(SIGPIPE,SIG_IGN);
    result=0;
    while (!rt_interrupted) {
        int peer=accept4(fd,NULL,NULL,SOCK_CLOEXEC); if (peer<0) { if (errno==EINTR) continue; result=2; break; }
        struct ucred cred; socklen_t len=sizeof(cred);
        if (getsockopt(peer,SOL_SOCKET,SO_PEERCRED,&cred,&len) || cred.uid!=geteuid()) { ++errors; close(peer); continue; }
        ++session;
        if (source_pid!=cred.pid) {
            unconfirmed+=pending!=0; pending=0;
            source_pid=cred.pid; source_sequence=0; source_time=0;
        }
        uint64_t last=source_sequence,last_time=source_time;
        int recovery=pending; char *iface=NULL; char current_iface[16]={0};
        while (!rt_interrupted) {
            unsigned char packet[97]; ssize_t n=recv(peer,packet,sizeof(packet),0);
            if (n<0 && errno==EINTR) continue;
            if (n<0 && (errno==ECONNRESET || errno==ENOTCONN)) break;
            if (!n) break;
            canidps_frame f; unsigned kind,action,bypass;
            if (n<0 || canidps_decode(packet,(size_t)n,&f,&kind,&action,&bypass) || memcmp(f.definition_hash,p.definition,32) ||
                (current_iface[0] && strcmp(f.interface_name,current_iface))) { ++errors; break; }
            if (!iface) { strcpy(current_iface,f.interface_name); json_object *s=json_object_new_string(f.interface_name);
                iface=strdup(json_object_to_json_string_ext(s,JSON_C_TO_STRING_PLAIN)); json_object_put(s); if (!iface) { result=2; break; } }
            const char *actions[]={"forwarded","baseline_rejected","idps_drop","diagnostic_ignored"};
            /* Only the first packet of a same-pid reconnect may resolve the
             * preceding unanswered query; it is not a second input frame. */
            if (recovery) {
                recovery=0;
                if (kind==CANIDPS_OBSERVATION && bypass && action!=CANIDPS_DROPPED && same_frame(&f,&previous)) {
                    pending=0;
                    if (record(frames,&f,iface,run,p.hash_hex,session,"observation","",actions[action],1) ||
                        record(applications,&f,iface,run,p.hash_hex,session,"application","",actions[action],1)) { result=2; break; }
                    continue;
                }
                ++unconfirmed; pending=0;
            }
            if (kind==CANIDPS_APPLIED) {
                if (!pending || !same_frame(&f,&previous)) { ++errors; break; }
                pending=0; applied+=action==CANIDPS_DROPPED;
                if (record(applications,&f,iface,run,p.hash_hex,session,"application","",actions[action],bypass)) { result=2; break; }
                continue;
            }
            if (pending || f.sequence<=last || (last && f.timestamp_ns<last_time) || (kind==CANIDPS_QUERY && !enforce)) { ++errors; break; }
            gaps+=f.sequence-last-1;
            last=f.sequence; last_time=f.timestamp_ns; ++count;
            source_sequence=last; source_time=last_time;
            if (record(frames,&f,iface,run,p.hash_hex,session,"observation","",kind==CANIDPS_QUERY ? "pending":actions[action],bypass)) { result=2; break; }
            if (f.status && f.status!=CANIDPS_DIAGNOSTIC_STATUS && record(events,&f,iface,run,p.hash_hex,session,"security","GATEWAY_INPUT_REJECTED","baseline_reject",0)) { result=2; break; }
            const pattern *r=match(&p,&f); candidates+=r!=NULL;
            if (r && record(events,&f,iface,run,p.hash_hex,session,"security",r->name,enforce ? "drop_candidate":"observe_candidate",0)) { result=2; break; }
            if (kind==CANIDPS_QUERY) {
                unsigned char reply[56]; canidps_encode_reply(reply,f.sequence,r ? CANIDPS_DROP:CANIDPS_ALLOW,p.hash);
                previous=f; pending=1;
                if (send(peer,reply,sizeof(reply),MSG_NOSIGNAL)!=(ssize_t)sizeof(reply)) {
                    /* A client timing out is a transport disconnect, not a
                     * malformed protocol packet. Preserve its pending query. */
                    if (errno!=EPIPE && errno!=ECONNRESET && errno!=ENOTCONN) result=2;
                    break;
                }
            }
        }
        /* An empty or malformed first reconnect consumes this one opportunity. */
        if (recovery) { unconfirmed+=pending!=0; pending=0; }
        free(iface); close(peer);
        if (result || once) break;
    }
    unconfirmed+=pending!=0;
    {
        if (frames) { int bad=fflush(frames)!=0; if (fclose(frames)!=0) bad=1; frames=NULL; if (bad) result=2; }
        if (events) { int bad=fflush(events)!=0; if (fclose(events)!=0) bad=1; events=NULL; if (bad) result=2; }
        if (applications) { int bad=fflush(applications)!=0; if (fclose(applications)!=0) bad=1; applications=NULL; if (bad) result=2; }
        char digest[65]; if (rt_hash_file(policy_path,digest) || strcmp(digest,p.hash_hex)) result=2;
        json_object *m=json_object_new_object(); rt_jint(m,"schema_version",1); rt_jstr(m,"experiment_id",run);
        rt_jstr(m,"status",result ? "failed":rt_interrupted ? "interrupted":errors || gaps || unconfirmed ? "incomplete":"complete");
        rt_jstr(m,"mode",mode); rt_jstr(m,"policy_file_sha256",p.hash_hex); rt_jstr(m,"executable_sha256",exe);
        json_object_object_add(m,"prevention_enabled",json_object_new_boolean(enforce));
        rt_jstr(m,"definition_sha256",string(item(p.doc,"definition_sha256")));
        rt_jint(m,"frames",count); rt_jint(m,"candidates",candidates); rt_jint(m,"applied_drops",applied); rt_jint(m,"protocol_errors",errors);
        rt_jint(m,"unconfirmed",unconfirmed); rt_jint(m,"sequence_gaps",gaps); rt_jint(m,"sessions",session);
        rt_jstr(m,"claim_boundary","SIL local IPC; candidate != applied result; no physical CAN or OEM enforcement claim");
        if (rt_write_json(manifest_path,m)) result=2;
        json_object_put(m);
    }
end:
    if (result) fprintf(stderr,"canidpsd failed: policy, socket, output or recording error\n");
    if (frames && fclose(frames)) result=2;
    if (events && fclose(events)) result=2;
    if (applications && fclose(applications)) result=2;
    if (fd>=0) close(fd);
    if (bound) unlink(path);
    free(parent); free(manifest_path); free(p.rules); json_object_put(p.doc); return result;
}

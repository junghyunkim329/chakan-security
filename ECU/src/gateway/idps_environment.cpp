#include "idps_adapter.hpp"
#include <json-c/json.h>
#include <linux/if_link.h>
#include <linux/rtnetlink.h>
#include <net/if.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#include <cstring>
#include <string>
namespace sil::gateway {
bool idps_owned_interface(const char *name,const char *marker,const char *run,std::string &error)
{
    error="IDPS requires a root-owned marker for the current virtual interface and namespace";
    if (!name || !marker || !run || !*run) return false;
    struct stat ns{},file{}; if (stat("/proc/self/ns/net",&ns)) return false;
    int fd=open(marker,O_RDONLY|O_NOFOLLOW|O_CLOEXEC); if (fd<0) return false;
    if (fstat(fd,&file) || !S_ISREG(file.st_mode) || file.st_uid!=0 || (file.st_mode&0022)) { close(fd); return false; }
    json_object *m=json_object_from_fd(fd); close(fd); if (!m) return false;
    auto val=[m](const char *key) { json_object *v=nullptr; json_object_object_get_ex(m,key,&v); return v; };
    auto text=[&val](const char *key,const char *expected) { auto *v=val(key); return json_object_is_type(v,json_type_string) &&
        json_object_get_string_len(v)==static_cast<int>(std::strlen(expected)) && !std::strcmp(json_object_get_string(v),expected); };
    const unsigned index=if_nametoindex(name);
    bool ok=index && text("run_id",run) && text("interface",name) && text("kind","vxcan") &&
        json_object_is_type(val("namespace_inode"),json_type_int) && json_object_get_uint64(val("namespace_inode"))==ns.st_ino &&
        json_object_is_type(val("ifindex"),json_type_int) && json_object_get_uint64(val("ifindex"))==index;
    json_object_put(m); if (!ok) return false;
    fd=socket(AF_NETLINK,SOCK_RAW|SOCK_CLOEXEC,NETLINK_ROUTE); if (fd<0) return false;
    struct Request { nlmsghdr header; ifinfomsg link; } request{};
    request.header.nlmsg_len=NLMSG_LENGTH(sizeof(ifinfomsg)); request.header.nlmsg_type=RTM_GETLINK;
    request.header.nlmsg_flags=NLM_F_REQUEST; request.header.nlmsg_seq=1; request.link.ifi_index=static_cast<int>(index);
    sockaddr_nl kernel{}; kernel.nl_family=AF_NETLINK;
    char buffer[8192]; ssize_t n=-1;
    if (sendto(fd,&request,request.header.nlmsg_len,0,reinterpret_cast<sockaddr *>(&kernel),sizeof(kernel))>=0) n=recv(fd,buffer,sizeof(buffer),0);
    close(fd); if (n<=0) return false;
    int remaining=static_cast<int>(n); ok=false;
    for (auto *h=reinterpret_cast<nlmsghdr *>(buffer);NLMSG_OK(h,remaining);h=NLMSG_NEXT(h,remaining)) {
        if (h->nlmsg_type!=RTM_NEWLINK || h->nlmsg_seq!=1 || h->nlmsg_len<NLMSG_LENGTH(sizeof(ifinfomsg))) continue;
        auto *link=reinterpret_cast<ifinfomsg *>(NLMSG_DATA(h)); if (link->ifi_index!=static_cast<int>(index)) continue;
        int length=IFLA_PAYLOAD(h);
        for (auto *a=IFLA_RTA(link);RTA_OK(a,length);a=RTA_NEXT(a,length)) if (a->rta_type==IFLA_LINKINFO) {
            int nested=RTA_PAYLOAD(a);
            for (auto *k=reinterpret_cast<rtattr *>(RTA_DATA(a));RTA_OK(k,nested);k=RTA_NEXT(k,nested))
                if (k->rta_type==IFLA_INFO_KIND && RTA_PAYLOAD(k)==6 && !std::memcmp(RTA_DATA(k),"vxcan",6)) ok=true;
        }
    }
    if (ok) error.clear();
    return ok;
}
}

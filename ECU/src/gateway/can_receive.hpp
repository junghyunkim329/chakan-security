#pragma once
// Linux software ingress timestamps; preserve queue residence time in cache age.
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <limits>
#include <linux/can.h>
#include <linux/time_types.h>
#include <sys/socket.h>
#include <time.h>
namespace sil::gateway {
class CanReceive {
    std::int64_t max_offset_=std::numeric_limits<std::int64_t>::min();
    std::uint32_t last_drop_snapshot_=0;
    std::uint64_t kernel_drops_=0,metadata_errors_=0;
    static std::int64_t clock_ns(clockid_t clock) {
        timespec t{};
        if (clock_gettime(clock,&t)!=0) return -1;
        return t.tv_sec*1'000'000'000LL+t.tv_nsec;
    }
    bool sample() {
        // Monotonic first: the sampling interval can only overestimate age.
        const auto monotonic=clock_ns(CLOCK_MONOTONIC);
        const auto realtime=clock_ns(CLOCK_REALTIME);
        if (monotonic<0 || realtime<0) return false;
        max_offset_=std::max(max_offset_,realtime-monotonic);
        return true;
    }
public:
    bool enable(int fd) {
        const int enabled=1;
        return sample() && setsockopt(fd,SOL_SOCKET,SO_TIMESTAMPNS_NEW,&enabled,sizeof(enabled))==0 &&
            setsockopt(fd,SOL_SOCKET,SO_RXQ_OVFL,&enabled,sizeof(enabled))==0;
    }
    // Last delivered cumulative snapshots; drops after the last delivered packet
    // are not observable through this ancillary API.
    std::uint64_t kernel_drops() const { return kernel_drops_; }
    std::uint64_t metadata_errors() const { return metadata_errors_; }
    ssize_t read(int fd,can_frame &frame,std::int64_t &received) {
        received=-1;
        const bool before=sample();
        alignas(cmsghdr) char control[CMSG_SPACE(sizeof(__kernel_timespec))+CMSG_SPACE(sizeof(std::uint32_t))]{};
        iovec io{&frame,sizeof(frame)};
        msghdr message{};message.msg_iov=&io;message.msg_iovlen=1;
        message.msg_control=control;message.msg_controllen=sizeof(control);
        const auto size=recvmsg(fd,&message,0);
        if (size>=0 && (message.msg_flags&MSG_CTRUNC)) ++metadata_errors_;
        if (size>=0 && !(message.msg_flags&MSG_CTRUNC)) {
            for (auto *c=CMSG_FIRSTHDR(&message);c;c=CMSG_NXTHDR(&message,c)) {
                if (c->cmsg_level!=SOL_SOCKET || c->cmsg_type!=SO_RXQ_OVFL) continue;
                if (c->cmsg_len!=CMSG_LEN(sizeof(std::uint32_t))) { ++metadata_errors_;continue; }
                std::uint32_t snapshot=0;std::memcpy(&snapshot,CMSG_DATA(c),sizeof(snapshot));
                kernel_drops_+=static_cast<std::uint32_t>(snapshot-last_drop_snapshot_);
                last_drop_snapshot_=snapshot;
            }
        }
        if (!before || !sample() || size!=static_cast<ssize_t>(sizeof(frame)) ||
            (message.msg_flags&(MSG_TRUNC|MSG_CTRUNC))) return size;
        for (auto *c=CMSG_FIRSTHDR(&message);c;c=CMSG_NXTHDR(&message,c)) {
            if (c->cmsg_level!=SOL_SOCKET || c->cmsg_type!=SO_TIMESTAMPNS_NEW ||
                c->cmsg_len!=CMSG_LEN(sizeof(__kernel_timespec))) continue;
            __kernel_timespec timestamp{};std::memcpy(&timestamp,CMSG_DATA(c),sizeof(timestamp));
            if (timestamp.tv_sec<0 || timestamp.tv_nsec<0 || timestamp.tv_nsec>=1'000'000'000 ||
                timestamp.tv_sec>(INT64_MAX-timestamp.tv_nsec)/1'000'000'000) return size;
            const auto realtime=timestamp.tv_sec*1'000'000'000LL+timestamp.tv_nsec;
            const auto now=clock_ns(CLOCK_MONOTONIC);
            if (max_offset_<0 || realtime-max_offset_>now || now<0) return size;
            received=std::max<std::int64_t>(0,realtime-max_offset_);
            break;
        }
        return size;
    }
};
}

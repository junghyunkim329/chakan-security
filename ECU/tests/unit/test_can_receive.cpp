// Queued frames must retain ingress age across successful but slow IDPS decisions.
#include "can_receive.hpp"
#include "can_input_validator.hpp"
#include "idps_adapter.hpp"
#include "sil_test.h"
#include <chrono>
#include <cstdio>
#include <string>
#include <mutex>
#include <thread>
#include <sys/socket.h>
#include <unistd.h>
#include <poll.h>
using namespace sil::gateway;
static std::int64_t mono() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
int main(int argc,char **argv) {
    if (argc==5 && std::string(argv[1])=="overflow") {
        const int fd=std::stoi(argv[2]);
        CanReceive receiver;CHECK(receiver.enable(fd));
        auto *client=canidps_client_create(argv[3],1,20'000,argv[4],0);
        CHECK(client!=nullptr);if (!client) return TEST_REPORT();
        std::puts("READY");std::fflush(stdout);
        unsigned frames=0,markers=0;bool drained=false;
        while (markers<2) {
            pollfd ready{fd,POLLIN,0};
            if (poll(&ready,1,200)<=0) {
                if (!drained) { std::puts("DRAINED");std::fflush(stdout);drained=true; }
                else { CHECK(false);break; }
                continue;
            }
            can_frame raw{};std::int64_t received=-1;
            CHECK_EQ_INT(receiver.read(fd,raw,received),sizeof(raw));
            CHECK(received>0);++frames;
            if (frames==1) {
                canidps_frame query{};query.sequence=1;query.timestamp_ns=received;
                query.can_id=raw.can_id;query.dlc=raw.can_dlc;
                std::strcpy(query.interface_name,"vxcan_gw");
                CHECK_EQ_INT(canidps_client_decide(client,&query),CANIDPS_BYPASS);
            }
            markers+=raw.can_id==0x7ff;
        }
        canidps_client_stats stats{};canidps_client_get_stats(client,&stats);
        CHECK_EQ_INT(stats.bypasses,1);CHECK(stats.max_query_ns>=20'000'000);
        std::printf("{\"received\":%u,\"kernel_rx_drops\":%llu,\"max_query_ns\":%llu}\n",frames,
            static_cast<unsigned long long>(receiver.kernel_drops()),
            static_cast<unsigned long long>(stats.max_query_ns));
        canidps_client_destroy(client);return TEST_REPORT();
    }
    if (argc==1) {
        int pair[2]{-1,-1};
        const auto opened=socketpair(AF_UNIX,SOCK_DGRAM,0,pair);
        CHECK_EQ_INT(opened,0);if (opened!=0) return TEST_REPORT();
        CanReceive receiver;CHECK(receiver.enable(pair[0]));
        can_frame frame{};std::int64_t received=-1;
        const auto sent=mono();
        CHECK_EQ_INT(send(pair[1],&frame,sizeof(frame),0),sizeof(frame));
        std::this_thread::sleep_for(std::chrono::milliseconds(60));
        CHECK_EQ_INT(receiver.read(pair[0],frame,received),sizeof(frame));
        CHECK(received>=sent-1'000'000 && received<=sent+1'000'000);
        CHECK(mono()-received>=50'000'000);
        const int disabled=0;
        CHECK_EQ_INT(setsockopt(pair[0],SOL_SOCKET,SO_TIMESTAMPNS_NEW,&disabled,sizeof(disabled)),0);
        CHECK_EQ_INT(send(pair[1],&frame,sizeof(frame),0),sizeof(frame));
        CHECK_EQ_INT(receiver.read(pair[0],frame,received),sizeof(frame));
        CHECK_EQ_INT(received,-1); // No dequeue-time fallback.
        CHECK(receiver.enable(pair[0]));
        char oversized[sizeof(frame)+1]{};
        CHECK_EQ_INT(send(pair[1],oversized,sizeof(oversized),0),sizeof(oversized));
        receiver.read(pair[0],frame,received);
        CHECK_EQ_INT(received,-1); // Truncated packets never become fresh state.
        close(pair[0]);close(pair[1]);
        return TEST_REPORT();
    }
    if (argc!=4) return 2;
    const int fd=std::stoi(argv[1]);
    CanReceive receiver;
    CHECK(receiver.enable(fd));
    IdpsAdapter adapter(argv[2],true,20'000,argv[3],false,"vxcan_gw");
    VehicleStateCache cache; CanInputValidator validator; std::mutex mutex;
    std::puts("READY");std::fflush(stdout);
    for (int i=0;i<16;i++) {
        can_frame raw{}; std::int64_t received=-1;
        CHECK_EQ_INT(receiver.read(fd,raw,received),sizeof(raw));
        CHECK(received>0 && received<=mono());
        sil_pdu_frame_t decoded{};
        const auto status=validator.validate(raw,decoded);CHECK_EQ_INT(status,SIL_OK);
        adapter.apply(raw,decoded,status,received,cache,mutex);
    }
    const auto now=mono();
    std::printf("ingress_age_ns=%lld bypasses=%llu\n",
        static_cast<long long>(now-cache.health(SIL_PDU_PT_ENGINESTATUS).last_rx_ns),
        static_cast<unsigned long long>(adapter.stats().bypasses));
    CHECK_EQ_INT(adapter.stats().bypasses,0);
    CHECK_EQ_INT(adapter.blocked(),0);
    CHECK(now-cache.health(SIL_PDU_PT_ENGINESTATUS).last_rx_ns>=50'000'000);
    CHECK(cache.freshness(SIL_PDU_PT_ENGINESTATUS,now)==Freshness::Stale);
    CHECK(!cache.ignition_ok(now));
    return TEST_REPORT();
}

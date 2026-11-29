#include "idps_adapter.hpp"
#include "can_input_validator.hpp"
#include "body_control.hpp"
#include "sil_test.h"
#include <mutex>
#include <cstring>
#include <cstdio>
using namespace sil::gateway;
int main(int argc,char **argv)
{
    if (argc==2 && !std::strcmp(argv[1],"--definition")) {
        std::puts(IdpsAdapter::definition_hash());return 0;
    }
    VehicleStateCache cache;
    CanInputValidator validator;
    std::mutex mutex;
    IdpsAdapter observer("/nonexistent-idps-test/socket",false,0,nullptr,false,"vxcan_gw");
    CHECK(observer.valid());
    can_frame raw{}; raw.can_id=SIL_PT_ENGINESTATUS_ID; raw.len=8;
    std::int32_t values[SIL_MAX_SIGNALS]{};
    values[SIL_PT_ENGINESTATUS_RPM]=1000;
    values[SIL_PT_ENGINESTATUS_COOLANT]=900;
    CHECK_EQ_INT(sil_pdu_encode(&sil_pdus[SIL_PDU_PT_ENGINESTATUS],values,0,sil_flags_t{true,false,false},raw.data),SIL_OK);
    sil_pdu_frame_t decoded{};
    auto status=validator.validate(raw,decoded);
    observer.apply(raw,decoded,status,1000,cache,mutex);
    CHECK_EQ_INT(cache.snapshot(1001).rpm,1000);
    CHECK_EQ_INT(observer.blocked(),0);
    CHECK_EQ_INT(observer.stats().queue_drops,1);
    CHECK(!cache.ignition_ok(1001));
    IdpsAdapter unavailable("/nonexistent-idps-test/socket",true,1000,
        "0000000000000000000000000000000000000000000000000000000000000000",false,"vxcan_gw");
    CHECK(unavailable.valid());
    values[SIL_PT_ENGINESTATUS_RPM]=2000;
    values[SIL_PT_ENGINESTATUS_IGNITION_ON]=1;
    CHECK_EQ_INT(sil_pdu_encode(&sil_pdus[SIL_PDU_PT_ENGINESTATUS],values,1,sil_flags_t{true,false,false},raw.data),SIL_OK);
    status=validator.validate(raw,decoded);
    unavailable.apply(raw,decoded,status,2000,cache,mutex);
    CHECK_EQ_INT(cache.snapshot(2001).rpm,2000);
    CHECK_EQ_INT(unavailable.stats().bypasses,1);
    CHECK(cache.ignition_ok(2001));
    sil::lin::LinMaster lin(2000);
    sil::body::BodyControl body(5,500'000'000); // Existing Gateway configuration.
    auto allowed=body.request(sil::body::kSetWindowPosition,true,{50},2001,cache.ignition_ok(2001),lin,1);
    CHECK(allowed.pending);
    raw.data[7]^=1; decoded={}; status=validator.validate(raw,decoded);
    unavailable.apply(raw,decoded,status,3000,cache,mutex);
    CHECK_EQ_INT(status,SIL_ERR_CRC);
    CHECK_EQ_INT(cache.snapshot(3001).rpm,2000);
    CHECK_EQ_INT(unavailable.blocked(),0);
    const auto stale=2000+30'000'000; // Existing 0x100 period 10ms, freshness boundary 3 periods.
    CHECK(!cache.ignition_ok(stale));
    auto denied=body.request(sil::body::kSetWindowPosition,true,{50},stale,cache.ignition_ok(stale),lin,2);
    CHECK(!denied.pending);
    CHECK_EQ_INT(denied.code,sil::body::kStateRejected);
    CHECK_EQ_INT(sil_pdu_encode(&sil_pdus[SIL_PDU_PT_ENGINESTATUS],values,2,sil_flags_t{true,false,false},raw.data),SIL_OK);
    decoded={};status=validator.validate(raw,decoded);
    CHECK_EQ_INT(status,SIL_OK);
    unavailable.apply(raw,decoded,status,stale+1,cache,mutex);
    CHECK(cache.ignition_ok(stale+2));
    auto recovered=body.request(sil::body::kSetWindowPosition,true,{50},stale+2,cache.ignition_ok(stale+2),lin,3);
    CHECK(recovered.pending);
    if (argc==3) {
        // Optional integration path: actual C worker must match RPM=7000.
        VehicleStateCache live;
        CanInputValidator live_validator;
        IdpsAdapter prevention(argv[1],true,20'000,argv[2],false,"vxcan_gw");
        sil::lin::LinMaster live_lin(1'000'000'000);
        sil::body::BodyControl live_body(5,500'000'000);
        auto deliver=[&](unsigned counter,int rpm,std::int64_t time) {
            values[SIL_PT_ENGINESTATUS_RPM]=rpm;
            CHECK_EQ_INT(sil_pdu_encode(&sil_pdus[SIL_PDU_PT_ENGINESTATUS],values,counter,sil_flags_t{true,false,false},raw.data),SIL_OK);
            decoded={};const auto validation=live_validator.validate(raw,decoded);
            CHECK_EQ_INT(validation,SIL_OK);
            prevention.apply(raw,decoded,validation,time,live,mutex);
        };
        deliver(0,1000,1'000'000'000);
        CHECK(live.ignition_ok(1'000'000'001));
        deliver(1,7000,1'020'000'000);
        CHECK_EQ_INT(prevention.blocked(),1);
        CHECK_EQ_INT(live.health(SIL_PDU_PT_ENGINESTATUS).last_rx_ns,1'000'000'000);
        CHECK_EQ_INT(live.snapshot(1'030'000'000).rpm,1000);
        CHECK(!live.ignition_ok(1'030'000'000));
        auto blocked_window=live_body.request(sil::body::kSetWindowPosition,true,{50},1'030'000'000,live.ignition_ok(1'030'000'000),live_lin,1);
        CHECK(!blocked_window.pending);
        CHECK_EQ_INT(blocked_window.code,sil::body::kStateRejected);
        deliver(2,1000,1'031'000'000);
        CHECK(live.ignition_ok(1'031'000'001));
        auto restored=live_body.request(sil::body::kSetWindowPosition,true,{50},1'031'000'001,live.ignition_ok(1'031'000'001),live_lin,2);
        CHECK(restored.pending);
    }
    return TEST_REPORT();
}

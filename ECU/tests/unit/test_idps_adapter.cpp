#include "idps_adapter.hpp"
#include "can_input_validator.hpp"
#include "sil_test.h"
#include <mutex>
using namespace sil::gateway;
int main()
{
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
    IdpsAdapter unavailable("/nonexistent-idps-test/socket",true,1000,
        "0000000000000000000000000000000000000000000000000000000000000000",false,"vxcan_gw");
    CHECK(unavailable.valid());
    values[SIL_PT_ENGINESTATUS_RPM]=2000;
    CHECK_EQ_INT(sil_pdu_encode(&sil_pdus[SIL_PDU_PT_ENGINESTATUS],values,1,sil_flags_t{true,false,false},raw.data),SIL_OK);
    status=validator.validate(raw,decoded);
    unavailable.apply(raw,decoded,status,2000,cache,mutex);
    CHECK_EQ_INT(cache.snapshot(2001).rpm,2000);
    CHECK_EQ_INT(unavailable.stats().bypasses,1);
    raw.data[7]^=1; decoded={}; status=validator.validate(raw,decoded);
    unavailable.apply(raw,decoded,status,3000,cache,mutex);
    CHECK_EQ_INT(status,SIL_ERR_CRC);
    CHECK_EQ_INT(cache.snapshot(3001).rpm,2000);
    CHECK_EQ_INT(unavailable.blocked(),0);
    return TEST_REPORT();
}

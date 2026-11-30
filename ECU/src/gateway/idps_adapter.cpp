#include "idps_adapter.hpp"
#include "sil_idps_identity.h"
#include <cstring>
#include <limits>
namespace sil::gateway {
IdpsAdapter::IdpsAdapter(const char *path,bool enforce,std::uint64_t timeout_us,const char *hash,bool reconnect,const char *iface):enforce_(enforce)
{
    if (iface && *iface && std::strlen(iface)<sizeof(interface_) && canidps_unhex(CANIDPS_DEFINITION_SHA256,identity_,32)==0) {
        std::strcpy(interface_,iface);
        client_=canidps_client_create(path,enforce ? 1:0,timeout_us,hash,reconnect ? 1:0);
    }
}
IdpsAdapter::~IdpsAdapter() { canidps_client_destroy(client_); }
const char *IdpsAdapter::definition_hash() { return CANIDPS_DEFINITION_SHA256; }
canidps_frame IdpsAdapter::frame(const can_frame &raw,std::int64_t now,std::uint32_t status)
{
    canidps_frame f{};
    if (sequence_==std::numeric_limits<std::uint64_t>::max()) { canidps_client_destroy(client_); client_=nullptr; return f; }
    f.sequence=++sequence_; f.timestamp_ns=static_cast<std::uint64_t>(now); f.can_id=raw.can_id; f.status=status; f.dlc=raw.len;
    std::memcpy(f.data,raw.data,8); std::memcpy(f.definition_hash,identity_,32);
    std::strcpy(f.interface_name,interface_); return f;
}
void IdpsAdapter::apply(const can_frame &raw,const sil_pdu_frame_t &decoded,sil_status_t status,std::int64_t now,VehicleStateCache &cache,std::mutex &mutex)
{
    auto f=frame(raw,now,static_cast<std::uint32_t>(status));
    unsigned verdict=CANIDPS_ALLOW;
    if (enforce_ && status==SIL_OK) verdict=canidps_client_decide(client_,&f);
    const bool blocked=status==SIL_OK && verdict==CANIDPS_DROP;
    {
        std::lock_guard<std::mutex> lock(mutex);
        if (blocked) ++blocked_; else cache.on_frame(status,decoded,now);
    }
    const unsigned action=status!=SIL_OK ? CANIDPS_BASELINE_REJECTED:blocked ? CANIDPS_DROPPED:CANIDPS_FORWARDED;
    canidps_client_applied(client_,&f,action,verdict==CANIDPS_BYPASS);
}
void IdpsAdapter::diagnostic(const can_frame &raw,std::int64_t now)
{
    auto f=frame(raw,now,CANIDPS_DIAGNOSTIC_STATUS);
    canidps_client_applied(client_,&f,CANIDPS_DIAGNOSTIC_IGNORED,0);
}
canidps_client_stats IdpsAdapter::stats() const { canidps_client_stats s{}; canidps_client_get_stats(client_,&s); return s; }
}

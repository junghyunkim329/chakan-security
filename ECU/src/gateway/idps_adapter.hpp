#pragma once
#include "canidps.h"
#include "can_input_validator.hpp"
#include "vehicle_state_cache.hpp"
#include <string>
#include <mutex>
namespace sil::gateway {
class IdpsAdapter {
public:
    IdpsAdapter(const char *path,bool enforce,std::uint64_t timeout_us,const char *policy_hash,bool reconnect,const char *interface_name);
    ~IdpsAdapter();
    IdpsAdapter(const IdpsAdapter&)=delete;
    IdpsAdapter& operator=(const IdpsAdapter&)=delete;
    bool valid() const { return client_!=nullptr; }
    void apply(const can_frame &raw,const sil_pdu_frame_t &decoded,sil_status_t status,std::int64_t now,VehicleStateCache &cache,std::mutex &mutex);
    void diagnostic(const can_frame &raw,std::int64_t now);
    canidps_client_stats stats() const;
    std::uint64_t blocked() const { return blocked_; }
    static const char *definition_hash();
private:
    canidps_frame frame(const can_frame &raw,std::int64_t now,std::uint32_t status);
    canidps_client *client_=nullptr;
    bool enforce_=false;
    std::uint64_t sequence_=0,blocked_=0;
    unsigned char identity_[32]{};
    char interface_[16]{};
};
bool idps_owned_interface(const char *ifname,const char *marker,const char *run_id,std::string &error);
}

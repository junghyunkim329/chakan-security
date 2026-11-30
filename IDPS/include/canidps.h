#ifndef CANIDPS_H
#define CANIDPS_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
enum { CANIDPS_PACKET_SIZE=96, CANIDPS_REPLY_SIZE=56 };
/* User-approved SIL setting cap; not an OEM or real-time guarantee. No default. */
#define CANIDPS_MAX_TIMEOUT_US 20000u
enum { CANIDPS_OBSERVATION=1, CANIDPS_QUERY=2, CANIDPS_APPLIED=3 };
enum { CANIDPS_ALLOW=0, CANIDPS_DROP=1, CANIDPS_ERROR=2, CANIDPS_BYPASS=3 };
enum { CANIDPS_FORWARDED=0, CANIDPS_BASELINE_REJECTED=1, CANIDPS_DROPPED=2, CANIDPS_DIAGNOSTIC_IGNORED=3 };
#define CANIDPS_DIAGNOSTIC_STATUS UINT32_MAX
typedef struct {
    uint64_t sequence,timestamp_ns;
    uint32_t can_id,status;
    uint8_t dlc,data[8],definition_hash[32];
    char interface_name[16];
} canidps_frame;
int canidps_encode(unsigned char out[CANIDPS_PACKET_SIZE],const canidps_frame *frame,unsigned kind,unsigned action,unsigned flags);
int canidps_decode(const unsigned char *wire,size_t length,canidps_frame *frame,unsigned *kind,unsigned *action,unsigned *flags);
int canidps_encode_reply(unsigned char out[CANIDPS_REPLY_SIZE],uint64_t sequence,unsigned decision,const unsigned char hash[32]);
int canidps_decode_reply(const unsigned char *wire,size_t length,uint64_t *sequence,unsigned *decision,unsigned char hash[32]);
int canidps_unhex(const char *text,unsigned char *out,size_t bytes);
typedef struct canidps_client canidps_client;
typedef struct {
    uint64_t observations,sent,queue_drops,failures,queries,bypasses,drop_candidates,ack_failures,max_query_ns;
} canidps_client_stats;
/* enforce=0: no reply wait and no additional block. enforce=1 requires an
 * explicit whole-query timeout, expected policy hash and recovery choice.
 * reconnect=0 latches failed until process restart; 1 retries on later frames.
 * Recovery of stateless registered patterns is not temporal detector warm-up.
 */
canidps_client *canidps_client_create(const char *socket_path,int enforce,uint64_t timeout_us,const char *policy_hash,int reconnect);
unsigned canidps_client_decide(canidps_client *client,const canidps_frame *frame);
int canidps_client_applied(canidps_client *client,const canidps_frame *frame,unsigned action,int bypassed);
void canidps_client_get_stats(const canidps_client *client,canidps_client_stats *out);
void canidps_client_destroy(canidps_client *client);
#ifdef __cplusplus
}
#endif
#endif

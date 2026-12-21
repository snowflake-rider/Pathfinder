#ifndef AIG_CLIENT_H
#define AIG_CLIENT_H

#include <stdint.h>
#include "aig_protocol.h"

typedef struct aig_client aig_client_t;

/* hostport: "192.168.0.100:9000" 형식 (192.168.0.100 = Pi<->AI-G 랜선 직결 시 두 기기 간 연결 IP).
 * 실제 연결은 첫 추론 때 한다. */
aig_client_t *aig_client_create(const char *hostport, int timeout_ms);

/*
 * RGB24 프레임을 AI-G 로 보내고 검출 결과를 받는다.
 * 반환: 검출 개수(0 이상), 실패 시 -1 (연결은 다음 호출에서 자동으로 다시 맺는다)
 */
int aig_client_infer(aig_client_t *c, const uint8_t *rgb, int w, int h,
                     aig_det_t *dets, int max_dets, uint32_t *infer_us);
void aig_client_destroy(aig_client_t *c);

#endif

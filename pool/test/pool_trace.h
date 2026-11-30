// SPDX-License-Identifier: Apache-2.0
#ifndef VOS_POOL_TEST_TRACE_H
#define VOS_POOL_TEST_TRACE_H

#include "vos_elastic_pool.h"

enum vos_pool_event_kind {
  VOS_PEV_ZERO,
  VOS_PEV_GRANT,
  VOS_PEV_WRITE,
  VOS_PEV_RELEASE,
  VOS_PEV_BARRIER_DONE,
  VOS_PEV_SWEEP_BEGIN,
  VOS_PEV_SWEEP_END
};

void vos_pool_fixture_record(const struct vos_pool *pool, enum vos_pool_event_kind kind,
                             uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3, uint64_t a4);

#endif

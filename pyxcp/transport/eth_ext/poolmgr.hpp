/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */


#if !defined(__POOLMGR_H)
#define __POOLMGR_H

#include "win/periodata.hpp"
#include <memory>
#include <memory_resource>

/*
 *
 * PoolManager holds various resource pools.
 *
 *
 */

class PoolManager {
public:
    static PerIoData * acquire_iod(size_t bufferSize = 128);
    static void release_iod(PerIoData * data);

private:
    static std::pmr::synchronized_pool_resource m_resource;
};


#endif // __POOLMGR_H

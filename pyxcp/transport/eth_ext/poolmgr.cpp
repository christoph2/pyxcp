/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */

#include "poolmgr.hpp"

#include <memory_resource>

// Shared by IOCP workers and sockets so pooled allocations can be reused across handles.
std::pmr::synchronized_pool_resource PoolManager::m_resource;

PerIoData * PoolManager::acquire_iod(size_t bufferSize) {
    std::pmr::polymorphic_allocator<PerIoData> allocator {&m_resource};
    PerIoData * data = allocator.allocate(1);
    try {
        std::allocator_traits<decltype(allocator)>::construct(allocator, data, bufferSize, &m_resource);
    } catch (...) {
        allocator.deallocate(data, 1);
        throw;
    }
    return data;
}

void PoolManager::release_iod(PerIoData * data) {
    std::pmr::polymorphic_allocator<PerIoData> allocator {&m_resource};
    std::allocator_traits<decltype(allocator)>::destroy(allocator, data);
    allocator.deallocate(data, 1);
}

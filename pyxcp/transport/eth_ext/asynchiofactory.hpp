/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */

#if !defined(__ASYNCHIOFACTORY_HPP)
#define __ASYNCHIOFACTORY_HPP

#include <memory>
#include <optional>

#include "iasyncioservice.hpp"

#if defined(_WIN32)
    #include "iocp.hpp"
#elif defined(__APPLE__) || defined(__FreeBSD__)
    #include "kqueue.hpp"
#else
    #include "epoll.hpp"
#endif


inline std::unique_ptr<IAsyncIoService> createAsyncIoService(IoCallbacks callbacks = {}, std::uint16_t readQueueDepth = 64, std::optional<std::uint16_t> bufferSize = std::nullopt)
{
    // A buffer size of 0 means "use defaults", same as std::nullopt.
    if (bufferSize && *bufferSize == 0) {
        bufferSize = std::nullopt;
    }
#if defined(_WIN32)
    return std::make_unique<IOCP>(std::move(callbacks), 1, 1, readQueueDepth, bufferSize);
#elif defined(__APPLE__) || defined(__FreeBSD__)
    return std::make_unique<Kqueue>(std::move(callbacks), readQueueDepth, std::move(bufferSize));
#else
    return std::make_unique<Epoll>(std::move(callbacks), readQueueDepth, std::move(bufferSize));
#endif
}

#endif // __ASYNCHIOFACTORY_HPP

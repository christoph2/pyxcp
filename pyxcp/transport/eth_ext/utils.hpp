/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */

#if !defined(__UTILS_HPP)
#define __UTILS_HPP

#if defined(_WIN32)
    #define ZeroOut(p, s)               ::SecureZeroMemory((p), (s))
    #define GET_LAST_SOCKET_ERROR()     WSAGetLastError()
    #define GET_LAST_ERROR()            GetLastError()
#else
    #include <stdlib.h>
    #include <errno.h>
    #include <time.h>

    #define ZeroOut(p, s)               ::memset((p), 0, (s))
    #define CopyMemory(d, s, l)         ::memcpy((d), (s), (l))
    #define GET_LAST_SOCKET_ERROR()     errno
    #define GET_LAST_ERROR()            errno
    void Sleep(unsigned ms);
#endif

#if defined(NDEBUG)
    #define DBG_PRINT(...)
#else
    #define DBG_PRINT(...)              printf(VA_ARGS)
#endif

// Both throw std::system_error with the last (socket) error: a library must never exit() the host process.
[[noreturn]] void SocketErrorExit(const char * method);
[[noreturn]] void OsErrorExit(const char * method);

#endif // __UTILS_HPP

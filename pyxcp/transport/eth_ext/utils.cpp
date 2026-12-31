/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */

#include <cstdio>

#include <string>
#include <system_error>

#include "utils.hpp"

#if defined(_WIN32)
    #include <Windows.h>
#else

#endif

void SocketErrorExit(const char * method)
{
    throw std::system_error(GET_LAST_SOCKET_ERROR(), std::system_category(), method);
}

void OsErrorExit(const char * method)
{
    throw std::system_error(GET_LAST_ERROR(), std::system_category(), method);
}

#if !defined(_WIN32)
/*
 *
 * Window-ish Sleep function for Linux.
 *
 */
void Sleep(unsigned ms)
{
    struct timespec value = {0}, rem = {0};

    value.tv_sec = ms / 1000;
    value.tv_nsec = (ms % 1000) * 1000 * 1000;
    nanosleep(&value, &rem);
}
#endif

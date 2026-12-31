/*
 * pyXCP
 *
 * (C) 2021-2026 by Christoph Schueler <github.com/Christoph2,
 *                                      cpu12.gems@googlemail.com>
 *
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#if !defined(__PERHANDLEDATA_HPP)
#define __PERHANDLEDATA_HPP

#include <Windows.h>

enum class HandleType {
    HANDLE_SOCKET,
    HANDLE_FILE,
    HANDLE_NAMED_PIPE,
    HANDLE_USER,
};


struct PerHandleData {
    HandleType m_handleType;
    HANDLE m_handle;
    DWORD m_seqNoSend;
    DWORD m_seqNoRecv;
    void * m_owner;  // Back-pointer to the owning AsyncClientSocket (set by its constructor).

    PerHandleData(HandleType handleType, const HANDLE& handle, void * owner = nullptr) :
        m_handleType(handleType), m_handle(handle), m_seqNoSend(0), m_seqNoRecv(0), m_owner(owner) {}
};


#endif // __PERHANDLEDATA_HPP

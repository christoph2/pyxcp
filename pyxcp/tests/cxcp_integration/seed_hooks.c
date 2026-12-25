#include "xcp.h"

bool Xcp_HookFunction_GetSeed(uint8_t resource, Xcp_1DArrayType *result) {
    static uint8_t seed[] = { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 };
    if (resource != XCP_RESOURCE_DAQ) {
        return false;
    }
    result->length = sizeof(seed);
    result->data = seed;
    return true;
}

bool Xcp_HookFunction_Unlock(uint8_t resource, Xcp_1DArrayType const *key) {
    return resource == XCP_RESOURCE_DAQ && key->length == 1 && key->data[0] == 0xA5;
}

#pragma once
#include <cstring>
#ifdef GROOVE_VOLATILE_DIAGNOSTIC
#define GROOVE_SD_ROOT "ht3sd:/groove-diag"
#define GROOVE_ROMFS_ROOT GROOVE_SD_ROOT "/romfs"
#else
#define GROOVE_SD_ROOT "ht3sd:/groove"
#define GROOVE_ROMFS_ROOT "ht3sd:/atmosphere/contents/0100D9F01D474000/romfs"
#endif
namespace groove {
inline bool safeSdRelative(const char* path) {
    if (!path || !*path) return false;
    const char* start=path;
    for (const char* p=path;;++p) {
        const char c=*p;
        if (c=='/' || !c) {
            const auto n=p-start;
            if (!n || (n==1 && *start=='.') || (n==2 && start[0]=='.' && start[1]=='.')) return false;
            if (!c) return true;
            start=p+1;
        } else if (!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||
                     c=='-'||c=='_'||c=='.')) return false;
    }
}
}

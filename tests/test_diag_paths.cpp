#include "sd_profile.hpp"
#include <cassert>
#include <cstring>
#include <initializer_list>
int main() {
    using groove::safeSdRelative;
    assert(!strcmp(GROOVE_SD_ROOT,"ht3sd:/groove-diag"));
    for(auto path:{"../groove","romfs/../groove","/groove","a//b","a/","a/./b","x\\z","sd:/groove","",".",".."})
        assert(!safeSdRelative(path));
    for(auto path:{"levels/org.example.a/manifest.json",".installer/lock","graph/prologue/remix/a_1"})
        assert(safeSdRelative(path));
}

// Boot-time report in module-owned RAM. No filesystem or engine initialization.
#include <hk/ro/RoUtil.h>
#include "sigs.hpp"
struct Observation { uint32_t version,status,checked,mismatches,firstMismatch; };
extern "C" {
__attribute__((used,retain,visibility("default"))) volatile Observation groove_observation{};
}
extern "C" void hkMain(){
    auto& out=groove_observation;
    out.version=1;
    const auto* module=hk::ro::getMainModule();
    if(!module){__atomic_store_n(&out.status,1u,__ATOMIC_RELEASE);return;}
    constexpr uint8_t id[]={3,255,74,59,236,150,189,227,162,227,124,227,170,76,170,12,174,137,53,168};
    auto* build=module->getBuildId();
    if(!build || __builtin_memcmp(build,id,sizeof(id))){__atomic_store_n(&out.status,2u,__ATOMIC_RELEASE);return;}
    const auto text=module->text();
    auto inspect=[&](const auto& list){
        for(const auto& site:list){
            auto offset=site.off;
            auto addr=module->range().start()+offset;
            bool valid=addr>=text.start() && addr<=text.end() && text.end()-addr>=8 && !(addr&3);
            auto p=reinterpret_cast<const volatile uint32_t*>(addr);
            if(!valid || p[0]!=site.w0 || p[1]!=site.w1){
                if(!out.mismatches)out.firstMismatch=offset;
                out.mismatches=out.mismatches+1;
            }
            out.checked=out.checked+1;
        }
    };
    inspect(kSigs);inspect(kSigsMulti);inspect(kSigsB2);inspect(kSigsV0);
    __atomic_store_n(&out.status,out.mismatches?3u:4u,__ATOMIC_RELEASE);
}

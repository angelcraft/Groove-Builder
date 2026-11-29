"""Run the linked diagnostic map initializer with an absent or invalid profile."""
from pathlib import Path
import struct
import sys
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_LR, UC_ARM64_REG_PC
from check_v0_arm64 import Module, CALLS, RET


class Profile(Module):
    def __init__(self, elf, content):
        super().__init__(elf)
        self.content=content
        self.names=[]
        self.ops=[]
        addr=self.symbols['_ZN2hk2ro12lookupSymbolEPKc']
        self.u.hook_add(UC_HOOK_CODE,self.lookup,begin=addr,end=addr)

    def lookup(self,u,*_):
        name=self.read(u.reg_read(UC_ARM64_REG_X0),96).split(b'\0')[0].decode()
        self.names.append(name)
        self.reply(CALLS+0x100+4*(len(self.names)-1))

    def reply(self,result):
        self.u.reg_write(UC_ARM64_REG_X0,result)
        self.u.reg_write(UC_ARM64_REG_PC,self.u.reg_read(UC_ARM64_REG_LR))

    def trap(self,u,pc,size,data):
        if pc==RET:return super().trap(u,pc,size,data)
        name=self.names[(pc-CALLS-0x100)//4]
        self.ops.append(name)
        arg=u.reg_read(UC_ARM64_REG_X0)
        if 'MountSdCard' in name:pass
        elif 'OpenFile' in name:
            path=self.read(u.reg_read(UC_ARM64_REG_X1),64).split(b'\0')[0]
            assert path==b'ht3sd:/groove-diag/profile.txt' and u.reg_read(UC_ARM64_REG_X2)==1
            if self.content is None:return self.reply(0x202)
            self.put(arg,struct.pack('<Q',1))
        elif 'GetFileSize' in name:self.put(arg,struct.pack('<q',len(self.content)))
        elif 'ReadFile' in name:self.put(u.reg_read(UC_ARM64_REG_X2),self.content)
        elif 'CloseFile' not in name:raise AssertionError('Unexpected filesystem operation: '+name)
        self.reply(0)


if __name__=='__main__':
    for content in (None,b'',b'groove-diag/2\n',b'groove-diag/1\r\n'):
        module=Profile(Path(sys.argv[1]),content)
        for _ in range(2):
            module.call('_ZN12_GLOBAL__N_19v0MapInitEv')
        assert sum('OpenFile' in n for n in module.ops)==1
        assert module.read(module.symbols['_ZN12_GLOBAL__N_15gFsOkE'],1)==bytes(1)
    print('Four rejected profiles, repeated map init, zero filesystem mutations (injected SDK)')

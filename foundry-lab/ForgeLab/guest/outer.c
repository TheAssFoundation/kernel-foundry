/* SPDX-License-Identifier: GPL-2.0-only
 * Disposable L1. Only the fixed L2 guest is launchable. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/wait.h>
#include <sys/ioctl.h>
#include <sys/utsname.h>
#include <termios.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <string.h>
#include <linux/kvm.h>
static _Noreturn void end(int rc){
    printf("KF OUTER code=%d\n",rc);fflush(NULL);reboot(RB_AUTOBOOT);
    while(1)pause();
}
int main(int argc,char**argv){
    if(getpid()!=1)return 110;
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=7 || mount("devtmpfs","/dev","devtmpfs",0,NULL) || mount("proc","/proc","proc",0,NULL)||mount("sysfs","/sys","sysfs",0,NULL))end(8);
    if(strcmp(argv[1],"reference")&&strcmp(argv[1],"candidate")&&strcmp(argv[1],"corrected"))end(9);
    char kern[96],line[512];
    snprintf(kern,sizeof(kern),"/lab/%s.bzImage",argv[1]);
    snprintf(line,sizeof(line),"console=ttyS0,115200 loglevel=7 panic=1 oops=panic rdinit=/init -- %s %s %s %s",argv[2],argv[3],argv[4],argv[5]);
    struct termios t;
    if(!tcgetattr(0,&t)){cfmakeraw(&t);tcsetattr(0,TCSANOW,&t);}
    int dev=open("/dev/kvm",O_RDWR|O_CLOEXEC);
    if(dev<0||ioctl(dev,KVM_GET_API_VERSION,0)!=12){
        puts("KF NESTED_UNAVAILABLE no usable KVM in L1");end(78);
    }
    close(dev);
    printf("KF NESTED tag=%s accel=kvm\n",argv[2]);
    pid_t pid=fork();
    if(pid<0)end(10);
    if(!pid){
        setenv("HOME","/tmp",1);
        execl("/usr/bin/qemu-system-x86_64","qemu-system-x86_64","-no-user-config","-nodefaults",
          "-L","/usr/share/qemu","-bios","/usr/share/seabios/bios-256k.bin","-machine","q35,accel=kvm",
          "-cpu","host","-smp",argv[3],"-m",argv[6],"-display","none","-monitor","none","-serial","stdio",
          "-nic","none","-no-reboot","-kernel",kern,"-initrd","/lab/probe.cpio","-append",line,(char*)0);
        perror("qemu exec");_exit(127);
    }
    int r;
    if(waitpid(pid,&r,0)!=pid || !WIFEXITED(r))end(11);
    end(WEXITSTATUS(r));
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Rootless OCI entry point. Stop before QEMU if host limits were ignored. */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sched.h>
#include <unistd.h>
#include <sys/prctl.h>
#include <sys/statvfs.h>
#include <stdint.h>
static void check(int ok,const char *s){if(!ok){fprintf(stderr,"KF RUNTIME BLOCKED %s\n",s);exit(64);}}
static long num(char *s,int lo,int hi){
    char *e;long v=strtol(s,&e,10);
    check(*s && !*e && v>=lo && v<=hi,"invalid number");return v;
}
int main(int n,char **a){
    check(n==10,"arguments");
    long quota=num(a[1],1,64),budget=num(a[2],512,1048576);
    cpu_set_t cpus;
    check(!sched_getaffinity(0,sizeof cpus,&cpus)&&CPU_COUNT(&cpus)<=quota,"CPU affinity");
    FILE *f=fopen("/sys/fs/cgroup/cpu.max","r");long long cpu,period,mem;
    check(f && fscanf(f,"%lld %lld",&cpu,&period)==2 && cpu>0 && period>0 && cpu<=period*quota,"cgroup v2 CPU limit");fclose(f);
    f=fopen("/sys/fs/cgroup/memory.max","r");
    check(f&&fscanf(f,"%lld",&mem)==1&&mem>0&&mem<=budget*1048576LL,"cgroup v2 memory limit");fclose(f);
    check(prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0)==1,"no-new-privileges");
    struct statvfs fs;
    check(statvfs("/",&fs)==0 && (fs.f_flag & ST_RDONLY),"read-only root");
    check(access("/dev/dri",F_OK)!=0 && access("/run/podman/podman.sock",F_OK)!=0,"unexpected device");
    int tcg=!strcmp(a[3],"tcg"),nested=!strcmp(a[3],"nested");
    check(tcg||nested||!strcmp(a[3],"kvm"),"accelerator");
    check(!strcmp(a[4],"reference")||!strcmp(a[4],"candidate")||!strcmp(a[4],"corrected"),"arm");
    check(strlen(a[5])==24 && strspn(a[5],"0123456789abcdef")==24,"tag");
    long cores=num(a[6],1,quota),mib=num(a[7],384,budget);
    num(a[8],1,128);num(a[9],1,1024);
    check(mib+(nested?1536:384)<=budget,"guest overhead");
    char smp[128],ram[36],kernel[64],line[512];
    snprintf(smp,sizeof(smp),"%ld,sockets=1,cores=%ld,threads=1",cores,cores);
    snprintf(ram,sizeof(ram),"%ld",mib+(nested?1024:0));
    snprintf(kernel,sizeof(kernel),"/lab/%s.bzImage",nested?"outer":a[4]);
    snprintf(line,sizeof(line),"console=ttyS0,115200 loglevel=7 panic=1 oops=panic rdinit=/init -- %s%s%s %ld %s %s%s%s",
        nested?a[4]:"",nested?" ":"",a[5],cores,a[8],a[9],nested?" ":"",nested?a[7]:"");
    printf("KF LIMITS tag=%s cpu=%lld/%lld memory=%lld affinity=%d layer=%s arm=%s\n",a[5],cpu,period,mem,CPU_COUNT(&cpus),a[3],a[4]);fflush(stdout);
    clearenv();setenv("HOME","/tmp",1);setenv("LC_ALL","C",1);
    execl("/usr/bin/qemu-system-x86_64","qemu-system-x86_64","-L","/usr/share/qemu","-bios","/usr/share/seabios/bios-256k.bin",
        "-nodefaults","-no-user-config","-display","none","-monitor","none","-nic","none","-serial","stdio",
        "-machine","q35","-accel",tcg?"tcg,thread=single":"kvm",tcg?"-icount":"-rtc",tcg?"shift=2,align=off,sleep=off":"base=utc","-cpu",tcg?"Nehalem":"host","-smp",smp,"-m",ram,"-kernel",kernel,
        "-initrd",nested?"/lab/outer.cpio.gz":"/lab/probe.cpio","-no-reboot","-append",line,(char*)0);
    perror("QEMU");return 126;
}

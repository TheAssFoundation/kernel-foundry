/* SPDX-License-Identifier: GPL-2.0-only
 * Disposable QEMU guest PID 1. No disk, network, shell, or host setup.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <errno.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dirent.h>
#include <sys/wait.h>
#include <sys/mount.h>
#include <sys/mman.h>
#include <sys/utsname.h>
#include <sys/reboot.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/sysinfo.h>
#include <signal.h>
#include <sched.h>
#include <termios.h>
#include <time.h>
#include <limits.h>
static const char *tag;
static int kmsg=-1;
static unsigned warnings,errors;
static void ring(void){
    if (kmsg<0) return;
    char s[8192]; ssize_t n;
    for (;;) {
        n=read(kmsg,s,sizeof(s)-1);
        if (n<0 && errno==EINTR) continue;
        if (n==-1 && errno==EAGAIN) break;
        if (n<1){printf("KF KMSG READ FAILED errno=%d\n",errno);errors++;break;}
        s[n]=0;
        unsigned pri;
        if(sscanf(s,"%u,",&pri)!=1){errors++;continue;}
        pri&=7;
        if(pri>4)continue;
        if(pri<4) errors++; else warnings++;
        printf("KF KMSG %s",s);
    }
}
static _Noreturn void stop(int failure){
    ring();
    printf("KF SUMMARY tag=%s status=%d errors=%u warnings=%u\n",tag,failure,errors,warnings);
    printf("KF RESTART tag=%s\n",tag);
    fflush(NULL);
    reboot(RB_AUTOBOOT);
    printf("KF REBOOT FAILED errno=%d\n",errno);
    for(;;) pause();
}
static _Noreturn void fail(const char *s){
    int e=errno;
    printf("KF ERROR %s errno=%d (%s)\n",s,e,strerror(e));
    stop(1);
}
static void require(int ok,const char *s){
    if(!ok){errno=0;fail(s);}
}
static void child(char *const args[]){
    pid_t pid=fork();
    if(pid==-1)fail("fork");
    if(!pid){
        int fd=open("/dev/null",O_RDONLY);
        if(fd<0 || dup2(fd,0)<0)_exit(126);
        execv(args[0],args);
        dprintf(2,"KF EXEC ERROR %s errno=%d\n",args[0],errno);
        _exit(127);
    }
    int status;
    while(waitpid(pid,&status,0)!=pid) if(errno!=EINTR)fail("waitpid");
    printf("KF CHILD %s code=%d signal=%d\n",args[0],WIFEXITED(status)?WEXITSTATUS(status):-1,
        WIFSIGNALED(status)?WTERMSIG(status):0);
    require(WIFEXITED(status) && WEXITSTATUS(status)==0,"child status");
}

/* Per-worker pattern checks, shared barriers and an exact sum under contention.
   There is no shell, drive, external storage or NIC. */
#include <stdatomic.h>
struct totals { _Atomic unsigned ready, begin, bad; _Atomic unsigned long long count; };
static int worker(unsigned cpu,unsigned rep,size_t bytes,struct totals *m){
    cpu_set_t s;CPU_ZERO(&s);CPU_SET(cpu,&s);
    if(sched_setaffinity(0,sizeof(s),&s))return 10;
    volatile uint64_t *a=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_ANONYMOUS|MAP_PRIVATE,-1,0);
    if(a==MAP_FAILED)return 11;
    size_t words=bytes/8;
    uint64_t salt=UINT64_C(0x4851be67de35802d) ^ ((uint64_t)cpu<<32) ^ rep;
    atomic_fetch_add(&m->ready,1);
    while(!atomic_load(&m->begin)) sched_yield();
    for(size_t i=0;i<words;i++){
        if(a[i]!=0)return 12;
        a[i]=i*UINT64_C(0x9e3779b97f4a7c15)^salt;
    }
    for(size_t i=words;i--;){
        if(a[i]!=(i*UINT64_C(0x9e3779b97f4a7c15)^salt))return 13;
        a[i]=~a[i];
    }
    for(size_t i=0;i<words;i++)
        if(a[i]!=~(i*UINT64_C(0x9e3779b97f4a7c15)^salt))return 14;
    /* 32768 exact arithmetic identities and one contended counter per worker. */
    volatile uint64_t b=rep+cpu+3;
    for(uint64_t i=1;i<=32768;i++){
        uint64_t u=i*UINT64_C(0xca69df4892ab47)^salt;
        if(u/b*b+u%b!=u || u%b>=b)return 15;
        atomic_fetch_add(&m->count,1);
    }
    return munmap((void*)a,bytes)?16:0;
}
static void run(unsigned n,unsigned step,unsigned mb){
    struct totals *m=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_ANONYMOUS|MAP_SHARED,-1,0);
    require(m!=MAP_FAILED,"shared state");
    pid_t kids[64];
    for(unsigned cpu=0;cpu<n;cpu++){
        pid_t p=fork();
        if(p<0)fail("fork worker");
        if(!p){int r=worker(cpu,step,(size_t)mb<<20,m);
            if(r){atomic_store(&m->bad,1);dprintf(2,"KF WORKER cpu=%u code=%d errno=%d\n",cpu,r,errno);}
            _exit(r);}
        kids[cpu]=p;
    }
    for(int i=0;i<30000 && atomic_load(&m->ready)!=n && !atomic_load(&m->bad);i++)usleep(1000);
    atomic_store(&m->begin,1);
    for(unsigned cpu=0;cpu<n;cpu++){
        int rc=0;
        require(waitpid(kids[cpu],&rc,0)==kids[cpu] && WIFEXITED(rc) && !WEXITSTATUS(rc),"worker exit");
    }
    require(m->ready==n && m->count==(uint64_t)n*32768 && !m->bad,"barrier or atomic sum");
    require(!munmap(m,4096),"unmap");
    ring(); if(errors||warnings)stop(1);
}
int main(int argc,char **argv){
    if(getpid()!=1)return 120;
    struct utsname u;setvbuf(stdout,NULL,_IONBF,0);
    tag=argc==5?argv[1]:"invalid";
    require(argc==5 && strlen(tag)==24 && !uname(&u),"arguments");
    unsigned n=atoi(argv[2]),rounds=atoi(argv[3]),mb=atoi(argv[4]);
    require(n>=1 && n<=64 && rounds>=1 && rounds<=128 && mb>=1 && mb<=2048,"limits");
    if(mount("proc","/proc","proc",0,NULL)||mount("sysfs","/sys","sysfs",0,NULL)||mount("devtmpfs","/dev","devtmpfs",0,NULL)) fail("virtual filesystems");
    kmsg=open("/dev/kmsg",O_RDONLY|O_NONBLOCK|O_CLOEXEC); if(kmsg<0)fail("kmsg");
    struct rlimit core={0,0};if(setrlimit(RLIMIT_CORE,&core))fail("core limit");
    long cpus=sysconf(_SC_NPROCESSORS_ONLN);
    struct sysinfo info;
    if(sysinfo(&info))fail("memory");
    unsigned long long ram=(unsigned long long)info.totalram*info.mem_unit;
    printf("KF BEGIN tag=%s pid=1 release=%s cpus=%ld usable=%llu\n",tag,u.release,cpus,ram);
    require(cpus==n && (ram>>20)>n*mb+64,"memory or CPU mismatch");
    ring();if(errors||warnings)stop(1);
    int serial=open("/dev/ttyS0",O_RDONLY|O_NONBLOCK|O_NOCTTY|O_CLOEXEC);
    struct termios term;
    if(serial>=0 && !tcgetattr(serial,&term)){cfmakeraw(&term);tcsetattr(serial,TCSANOW,&term);}
    char *cmd[]={"/euler",NULL};
    child(cmd);
    for(unsigned i=1;i<=rounds;i++){
        run(n,i,mb);
        printf("KF ROUND tag=%s round=%u of=%u workers=%u mib=%u atomic=%u\n",tag,i,rounds,n,n*mb,n*32768);
        char c;
        while(serial>=0 && read(serial,&c,1)==1)if(c=='P'){printf("KF PAUSED tag=%s\n",tag);stop(75);}
    }
    FILE *f=fopen("/proc/sys/kernel/tainted","r");
    unsigned long taint=0;require(f && fscanf(f,"%lu",&taint)==1 && !fclose(f),"taint check");
    printf("KF TAINT value=%lu\n",taint);
    require(taint==0,"tainted");stop(0);
}

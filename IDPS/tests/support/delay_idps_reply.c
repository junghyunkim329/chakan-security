#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

/* Test-only transport fault: pause exactly the first real worker response. */
ssize_t send(int fd,const void *buffer,size_t size,int flags)
{
    static int delayed;
    const char *gate=getenv("IDPS_TEST_REPLY_GATE");
    if (!delayed && gate && size==56 && !memcmp(buffer,"CIDP",4)) {
        delayed=1;
        char path[4096];
        snprintf(path,sizeof(path),"%s/ready",gate);
        FILE *file=fopen(path,"w"); if (file) fclose(file);
        snprintf(path,sizeof(path),"%s/release",gate);
        const struct timespec interval={0,1000000};
        while (access(path,F_OK)) nanosleep(&interval,NULL);
    }
    return syscall(SYS_sendto,fd,buffer,size,flags,NULL,0);
}
